"""Standard properties a collection owner can assert between two data objects"""

DCMI_TERMS = "http://purl.org/dc/terms/"
PROV = "http://www.w3.org/ns/prov#"
COLLECTION_PREDICATES = {
    DCMI_TERMS + name: {"term": "dcterms:" + name, "label": label, "definition": definition}
    for name, label, definition in (
        ("references", "References", "The source cites or points to the destination."),
        ("isPartOf", "Is part of", "The destination includes the source as a physical or logical part."),
        ("isVersionOf", "Is version of", "The source is a version, edition or adaptation of the destination."),
        ("requires", "Requires", "The source needs the destination for its function, delivery or coherence."),
    )
}
COLLECTION_PREDICATES[PROV + "wasDerivedFrom"] = {
    "term": "prov:wasDerivedFrom", "label": "Is derived from",
    "definition": "The object in From was produced using the object in To. Choose this only for documented derivation.",
}
