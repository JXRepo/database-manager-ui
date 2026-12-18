import uuid
from copy import copy
from datetime import timedelta

from django.db import connections, models, router, transaction
from django.contrib.auth.models import User
from django.core.validators import URLValidator

from apps.charts.projections import build_chart_summary
from apps.dyn_api.metadata_compat import field_value
from .collection_summary import build_object_summaries
from .graph_facets import INDEX_VERSION
from .object_storage import ObjectJSONField, STORAGE_FIELDS, check_storage_update, lookup_fields, object_fields


class Product(models.Model):
    """
    Store product information

    Returns
    -------
    str
        Product name
    """
    
    id    = models.AutoField(primary_key=True)
    name  = models.CharField(max_length = 100) 
    info  = models.CharField(max_length = 100, default = '')
    price = models.IntegerField(blank=True, null=True)

    def __str__(self):
        """
        Return product name

        Returns
        -------
        str
            Product name
        """
        return self.name


class JSONDataQuerySet(models.QuerySet):
    """
    Keep derived collection summaries consistent when raw metadata changes
    """

    def update(self, **kwargs):
        """
        Invalidate cached collection metadata during a direct data update

        Parameters
        ----------
        **kwargs : object
            Field assignments or expressions forwarded to Django.

        Returns
        -------
        int
            Number of updated records.
        """
        check_storage_update(kwargs)
        if "data" in kwargs:
            data = kwargs["data"]
            if hasattr(data, "resolve_expression"):
                if not all(name in kwargs for name in STORAGE_FIELDS):
                    raise ValueError("Object updates require complete JSON values.")
            else:
                kwargs.update(object_fields(data))
                kwargs["chart_summary"] = build_chart_summary(data)
                kwargs["data"] = lookup_fields(data)
            kwargs["collection_summary"] = None
            kwargs["graph_index_version"] = 0
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        """Send matching projections and images in Django's batched CASE updates"""
        if "data" not in fields:
            return super().bulk_update(objs, fields, batch_size)
        rows = []
        for obj in objs:
            row = copy(obj)
            row._prepare_storage()
            row.chart_summary = build_chart_summary(obj.data)
            row.data = lookup_fields(obj.data)
            rows.append(row)
        return super().bulk_update(rows, list(dict.fromkeys([*fields, *STORAGE_FIELDS])), batch_size)

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False,
                    update_conflicts=False, update_fields=None, unique_fields=None):
        """
        Prepare small summaries for records inserted without calling model save

        Parameters
        ----------
        objs : iterable of JSONData
            New records containing their original metadata.
        batch_size : int or None, optional
            Django insertion batch size.
        ignore_conflicts, update_conflicts : bool, optional
            Standard Django conflict behavior.
        update_fields, unique_fields : iterable of str or None, optional
            Fields used for a conflict update and its matching key.

        Returns
        -------
        list of JSONData
            Inserted objects returned by Django.
        """
        objs = list(objs)
        if update_conflicts:
            check_storage_update(update_fields)
        self._for_write = True
        using = self.db
        can_index = (not ignore_conflicts and connections[using].features.can_return_rows_from_bulk_insert
                     and (not update_conflicts or "data" in (update_fields or ())))
        projections = []
        for obj in objs:
            obj._prepare_storage()
            facets = [] if can_index else None
            obj.collection_summary, obj.chart_summary = build_object_summaries(obj.data, graph_facets=facets)
            obj.graph_index_version = INDEX_VERSION if can_index else 0
            projections.append(facets)
        if update_conflicts and update_fields and "data" in update_fields:
            update_fields = list(dict.fromkeys([
                *update_fields, *STORAGE_FIELDS, "collection_summary", "graph_index_version",
            ]))
        with transaction.atomic(using=using):
            records = super().bulk_create(
                objs, batch_size=batch_size, ignore_conflicts=ignore_conflicts,
                update_conflicts=update_conflicts, update_fields=update_fields,
                unique_fields=unique_fields,
            )
            if can_index:
                GraphFacet.store(using, {obj.pk: rows for obj, rows in zip(records, projections)},
                                 replace=update_conflicts)
            for obj in records:
                obj.__dict__.pop("hdf5_payload", None)
            return records


class JSONDataManager(models.Manager.from_queryset(JSONDataQuerySet)):
    """Avoid transferring the same HDF5 image twice on ordinary record reads"""

    def get_queryset(self):
        return super().get_queryset().defer("hdf5_payload", "chart_summary")


class JSONData(models.Model):
    """
    Store one unwrapped JSON data object

    Attributes
    ----------
    owner : User
        Owner of the data object
    data : dict
        Complete unwrapped JSON object, reconstructed on read
    hdf5_payload : bytes or None
        Compressed image for one object, absent for legacy JSON
    source_json_bytes : int or None
        Uncompressed JSON length for bounded reads
    source_json_digest : str or None
        Source fingerprint used by saved analyses
    collection_summary : dict or None
        Derived collection labels without raw arrays, or missing for legacy data
    chart_summary : bytes or None
        Compressed statistical labels, scalar values and series availability
    identifier_fingerprint : str
        Historical SHA256 digest retained for old records and unused by new uploads
    identifier_lookup : str
        Internal digest for matching identifiers under alternative field spellings
    size_bytes : int
        Persisted UTF-8 byte size for the JSON object
    access_type : str
        Access level ("c" or "all")
    uploaded_at : datetime
        Upload timestamp
    """

    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    data = ObjectJSONField()
    hdf5_payload = models.BinaryField(null=True, editable=False, serialize=False)
    source_json_bytes = models.PositiveBigIntegerField(null=True, editable=False, serialize=False)
    source_json_digest = models.CharField(max_length=32, null=True, editable=False, serialize=False)
    collection_summary = models.JSONField(null=True, blank=True, editable=False)
    chart_summary = models.BinaryField(null=True, editable=False, serialize=False)
    graph_index_version = models.PositiveSmallIntegerField(default=0, db_default=0, editable=False, db_index=True)
    identifier_fingerprint = models.CharField(
        max_length=64, blank=True, default="", db_index=True, editable=False,
    )
    identifier_lookup = models.CharField(
        max_length=64, blank=True, default="", db_index=True, editable=False,
    )
    size_bytes = models.PositiveBigIntegerField(default=0)
    access_type = models.CharField(max_length=10, default="c")
    shared_users = models.ManyToManyField(
        User,
        blank=True,
        related_name="shared_json_data",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    objects = JSONDataManager()

    def _prepare_storage(self):
        """Prepare the payload and read guards before any database write"""
        for name, value in object_fields(self.data).items():
            setattr(self, name, value)

    def save(self, *args, **kwargs):
        """
        Maintain lookup metadata while retaining the original JSON spelling

        Parameters
        ----------
        *args : object
            Standard model save arguments.
        **kwargs : object
            Standard model save options.
        """
        fields = kwargs.get("update_fields")
        check_storage_update(fields)
        deferred = self.get_deferred_fields()
        if fields is None and "data" in deferred and not kwargs.get("force_insert"):
            using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            if using == self._state.db:
                fields = {
                    field.attname for field in self._meta.concrete_fields
                    if not field.primary_key and field.attname not in deferred
                    and field.name not in {"collection_summary", "graph_index_version", *STORAGE_FIELDS}
                }
                kwargs["update_fields"] = fields
        if (fields is None and "data" not in deferred) or (fields and "data" in fields):
            self._prepare_storage()
            facets = []
            self.collection_summary, self.chart_summary = build_object_summaries(self.data, graph_facets=facets)
            self.graph_index_version = INDEX_VERSION
            if fields is not None:
                kwargs["update_fields"] = set(fields) | {*STORAGE_FIELDS, "collection_summary", "graph_index_version"}
            using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
            replace = self.pk is not None
            with transaction.atomic(using=using):
                super().save(*args, **kwargs)
                GraphFacet.store(using, {self.pk: facets}, replace=replace)
            self.__dict__.pop("hdf5_payload", None)
            return
        super().save(*args, **kwargs)

    def __str__(self):
        """
        Return a simple string representation

        Returns
        -------
        str
            Summary string
        """
        return f"{self.owner.username} - {self.access_type} - {self.id}"


class GraphFacet(models.Model):
    """Keep scalar evidence for one matching rule on one record-local node"""

    record = models.ForeignKey(JSONData, on_delete=models.CASCADE, related_name="graph_facets")
    node = models.CharField(max_length=100)
    kind = models.CharField(max_length=20)
    digest = models.CharField(max_length=64)
    evidence = models.JSONField()

    class Meta:
        indexes = [models.Index(fields=("kind", "digest", "record"), name="graph_matching_records")]
        constraints = [
            models.UniqueConstraint(fields=("record", "node", "kind"), name="graph_unique_node_rule"),
        ]

    @classmethod
    def store(cls, using, projections, *, replace):
        """Publish the new evidence inside the record write transaction"""
        facets = cls.objects.using(using)
        if replace:
            facets.filter(record_id__in=projections).delete()
        facets.bulk_create([cls(record_id=pk, **row) for pk, rows in projections.items() for row in rows],
                           batch_size=500)


class ResearchCollection(models.Model):
    """
    Keep a private, named set of research records without changing their access
    """

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="research_collections")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, max_length=2000)
    members = models.ManyToManyField(JSONData, blank=True, related_name="research_collections")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at", "-pk")

    def __str__(self):
        """
        Return the collection's title

        Returns
        -------
        str
            The supplied title.
        """
        return self.title


class SavedStudyAnalysis(models.Model):
    """
    Keep private research choices and notes beside their collection.
    """

    collection = models.ForeignKey(ResearchCollection, on_delete=models.CASCADE, related_name="saved_analyses")
    title = models.CharField(max_length=120)
    notes = models.TextField(blank=True, max_length=5000)
    state = models.JSONField(default=dict)
    source_digests = models.JSONField(default=dict, editable=False)
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at", "-pk")


class CollectionRelationship(models.Model):
    """
    Store one owner supplied directed link between members of a collection
    """

    collection = models.ForeignKey(ResearchCollection, on_delete=models.CASCADE, related_name="relationships")
    source = models.ForeignKey(JSONData, on_delete=models.CASCADE, related_name="outgoing_collection_relationships")
    target = models.ForeignKey(JSONData, on_delete=models.CASCADE, related_name="incoming_collection_relationships")
    label = models.CharField(max_length=120)
    predicate = models.CharField(max_length=64, blank=True, default="")
    evidence = models.TextField(max_length=1000, blank=True, default="", db_default="")
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("pk",)
        constraints = [
            models.CheckConstraint(condition=~models.Q(source=models.F("target")), name="collection_relationship_distinct_objects"),
            models.UniqueConstraint(fields=("collection", "source", "target", "label"), condition=models.Q(predicate=""),
                                    name="collection_relationship_unique_annotation"),
            models.UniqueConstraint(fields=("collection", "source", "target", "predicate"), condition=~models.Q(predicate=""),
                                    name="collection_relationship_unique_predicate"),
        ]


class TemporaryGraphSelection(models.Model):
    """
    Keep one bounded selection bucket independent of browser session saves
    """

    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    session_digest = models.CharField(max_length=64, unique=True, editable=False)
    selections = models.JSONField(default=dict)
    expires_at = models.DateTimeField(db_index=True)
    session_expires_at = models.DateTimeField(db_index=True)
    updated_at = models.DateTimeField(auto_now=True)


class RateLimitBucket(models.Model):
    """
    Store one fixed-window rate-limit bucket

    Attributes
    ----------
    scope : str
        Rate-limit scope name
    identifier_hash : str
        HMAC hash of the persisted identifier
    window_seconds : int
        Window size in seconds
    window_id : int
        Fixed-window identifier
    count : int
        Number of consumed actions in the window
    expires_at : datetime
        Time when the bucket expires
    """

    scope = models.CharField(max_length=32)
    identifier_hash = models.CharField(max_length=64)
    window_seconds = models.PositiveIntegerField()
    window_id = models.BigIntegerField()
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("scope", "identifier_hash", "window_seconds", "window_id"),
                name="unique_rate_limit_bucket",
            ),
        ]

    def __str__(self):
        """
        Return a simple bucket summary
        """
        return (
            f"{self.scope} - {self.identifier_hash[:12]} - "
            f"{self.window_seconds} - {self.window_id}"
        )


class RecoveryDispatch(models.Model):
    """Keep only an opaque destination and receipt time until a worker claims it"""

    MAX_AGE = timedelta(minutes=10)
    destination = models.CharField(max_length=64, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)


class UploadCapacityState(models.Model):
    """Keep the current site warning and the start of the active restriction"""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    level = models.PositiveSmallIntegerField(default=0, editable=False)
    restricted_since = models.DateTimeField(null=True, editable=False)


class UploadWorkerInstance(models.Model):
    """
    Identify one running web service and its upload worker
    """

    id = models.UUIDField(primary_key=True, editable=False)
    heartbeat_at = models.DateTimeField()


class UploadJob(models.Model):
    """
    Retain upload progress and confirmed results independently of a browser page
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    submission_id = models.UUIDField()
    instance_id = models.UUIDField(db_index=True)
    status = models.CharField(max_length=16, default="queued", db_index=True)
    ready = models.BooleanField(default=False)
    claim_token = models.UUIDField(null=True, editable=False)
    files = models.JSONField(default=list)
    staged_bytes = models.PositiveBigIntegerField(default=0)
    summary = models.TextField(blank=True)
    level = models.CharField(max_length=10, default="info")
    report_html = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deadline_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("owner", "submission_id"), name="unique_owner_upload_submission",
            ),
        ]


class AccountProfile(models.Model):
    """
    Store optional research profile fields for one user

    Attributes
    ----------
    user : User
        Account that owns this profile.
    display_name : str
        Optional research name, separate from the login username.
    institution : str
        Optional institution name.
    department : str
        Optional department within the institution.
    position : str
        Optional role at the institution.
    website : str
        Optional HTTP or HTTPS homepage.
    research_keywords : str
        Optional research interests as editable text.
    orcid : str
        Unverified legacy ORCID text.
    authenticated_orcid : str or None
        Verified ORCID identity returned by authentication.
    orcid_authenticated_at : datetime or None
        Time when the ORCID identity was authenticated.
    orcid_disconnected_at : datetime or None
        Most recent disconnect time used to reject older linking callbacks.
    getting_started_dismissed_at : datetime or None
        Time when the user finished or skipped the optional introduction.
    session_revision : int
        Login revision accepted for the account after remote sign out.
    recovery_email_digest : str
        Keyed proof that the current address was confirmed by this account.
    recovery_lookup : str
        Keyed inbox lookup for background password recovery.
    recovery_verified_at : datetime or None
        Earliest recovery request that can use this confirmation.
    """

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    display_name = models.CharField(max_length=255, blank=True)
    session_revision = models.PositiveBigIntegerField(default=0, db_default=0, editable=False)
    recovery_email_digest = models.CharField(max_length=64, blank=True, db_default="", default="", editable=False)
    recovery_lookup = models.CharField(max_length=64, db_index=True, blank=True, db_default="", default="", editable=False)
    recovery_verified_at = models.DateTimeField(null=True, editable=False)
    institution = models.CharField(max_length=255, blank=True)
    department = models.CharField(max_length=255, blank=True)
    position = models.CharField(max_length=255, blank=True)
    website = models.URLField(
        max_length=500,
        blank=True,
        validators=[URLValidator(schemes=["http", "https"])],
    )
    research_keywords = models.CharField(max_length=1000, blank=True)
    orcid = models.CharField(max_length=32, blank=True)
    authenticated_orcid = models.CharField(
        max_length=19,
        null=True,
        blank=True,
        unique=True,
        editable=False,
    )
    orcid_authenticated_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
    )
    orcid_disconnected_at = models.DateTimeField(
        null=True,
        blank=True,
        default=None,
        editable=False,
    )
    getting_started_dismissed_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False,
    )

    def __str__(self):
        """
        Return a simple profile summary
        """
        return f"{self.user.username} profile"


class DataNotification(models.Model):
    """
    Store one user notification

    Attributes
    ----------
    recipient : User
        User who receives the notification
    actor : User
        User who triggered the notification
    data_object : JSONData
        Data object related to the notification
    notification_type : str
        Notification category
    message : str
        User-facing notification text
    is_read : bool
        Whether the recipient has opened the notification
    created_at : datetime
        Notification creation timestamp
    """

    TYPE_SHARED_DATA = "shared_data"

    recipient = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="data_notifications",
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="sent_data_notifications",
    )
    data_object = models.ForeignKey(
        JSONData,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notification_type = models.CharField(max_length=50, default=TYPE_SHARED_DATA)
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("is_read", "-created_at")

    @classmethod
    def for_recipient(cls, user):
        """Only show a share while its recipient still has the matching grant"""
        return cls.objects.filter(
            recipient=user, notification_type=cls.TYPE_SHARED_DATA,
            data_object__access_type="c", data_object__shared_users=user,
        ).exclude(data_object__owner=user)

    @property
    def display_title(self):
        """
        Return the related data object's best display title

        Returns
        -------
        object
            Supplied identifier, title or a generic fallback.
        """
        return self.display_identifier or self.display_name

    @property
    def display_name(self):
        """
        Prefer the supplied title when showing the sharing history

        Returns
        -------
        object
            All recognized titles as readable text or the identifier fallback.
        """
        labels = self.object_labels if hasattr(self, "object_labels") else self.data_object.data
        title = field_value(labels, "title")
        if isinstance(title, list):
            title = ", ".join(str(value) for value in title)
        return title or self.display_identifier or "Data object"

    @property
    def display_identifier(self):
        """
        Read the identifier under its uploaded field spelling

        Returns
        -------
        object
            Original identifier value, if supplied.
        """
        labels = self.object_labels if hasattr(self, "object_labels") else self.data_object.data
        return field_value(labels, "identifier")

    def __str__(self):
        """
        Return a simple notification summary
        """
        return f"{self.recipient.username} - {self.notification_type} - {self.id}"
