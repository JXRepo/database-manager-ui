"""Definitions shared by the graph inspector, field mapping and JSON-LD export"""

from typing import NamedTuple


DCMI = "https://www.dublincore.org/specifications/dublin-core/dcmi-terms/"


class NodeType(NamedTuple):
    term: str
    label: str
    definition: str


class Relation(NamedTuple):
    label: str
    source: str
    target: str
    definition: str


NODE_TYPES = {
    "record": NodeType("dcmitype:Dataset", "Data object", "One uploaded simulation record."),
    "creator": NodeType("dcterms:Agent", "Creator", "One name credited with creating this record."),
    "software": NodeType("dcmitype:Software", "Software", "One software name recorded for the simulation."),
    "reference": NodeType("ReferenceEntry", "Reference", "One related resource string supplied by the author."),
    "job": NodeType("JobEntry", "Job", "A job explicitly described in the data object."),
    "phase": NodeType("PhaseEntry", "Phase", "One phase entry within this object."),
    "model": NodeType("ModelEntry", "Constitutive model", "One named model family recorded for a phase."),
    "loading": NodeType("LoadingCondition", "Loading condition", "One recorded set of mechanical boundary conditions."),
    "output": NodeType("ResultGroup", "Output", "A stress, total strain or plastic strain group in this object."),
    "series": NodeType("ResultSeries", "Result series", "One ordered sequence of mechanical values."),
    "geometry_origin": NodeType("GeometryOrigin", "Geometry origin", "Recorded details of how the simulation geometry was generated."),
    "snapshot": NodeType("MicrostructureSnapshot", "Microstructure snapshot", "One entry in the data object's ordered microstructure array."),
}

RELATIONS = {
    "dcterms:creator": Relation("Created by", "record", "creator", "Credits the named creator of this data object."),
    "usesSoftware": Relation("Uses software", "record", "software", "Identifies software listed for this simulation."),
    "hasReference": Relation("Lists reference", "record", "reference", "Records a related resource without assigning a dependency or citation direction."),
    "hasJob": Relation("Has job", "record", "job", "Identifies an explicit job entry. Its recorded user and settings are attributes of that job."),
    "hasPhase": Relation("Has phase", "record", "phase", "Identifies a phase entry described within this record."),
    "usesElasticModel": Relation("Uses elastic model", "phase", "model", "Identifies the elastic model named by this phase entry."),
    "usesPlasticModel": Relation("Uses plastic model", "phase", "model", "Identifies the plastic model named by this phase entry."),
    "usesDamageModel": Relation("Uses damage model", "phase", "model", "Identifies the damage model named by this phase entry."),
    "hasLoadingCondition": Relation("Has loading condition", "record", "loading", "Identifies a mechanical boundary condition supplied for this simulation."),
    "containsResults": Relation("Contains results", "record", "output", "Identifies a mechanical result group with one or more available series."),
    "hasSuppliedSeries": Relation("Has supplied series", "output", "series", "Identifies a series whose ordered values come from the uploaded result group."),
    "hasCalculatedSeries": Relation("Has calculated series", "output", "series", "Identifies an equivalent series calculated by the platform from components of this result group."),
    "hasGeometryOrigin": Relation("Has geometry origin", "record", "geometry_origin", "Identifies provenance supplied in this object's geometry origin field."),
    "hasMicrostructureSnapshot": Relation("Has microstructure snapshot", "record", "snapshot", "Identifies a microstructure snapshot recorded within this data object."),
}

ATTRIBUTES = {
    "fieldPath": "A field in the metadata compatibility view. Bracketed positions start at zero.",
    "inputPaths": "The component fields used to calculate an equivalent series.",
    "displayAttributes": "Label and display value pairs from the inspector. Large containers are summarized.",
    "samples": "The ordered sample values of one result series.",
    "sampleCount": "The number of values in the complete series.",
    "unit": "The unit recorded for this series.",
    "snapshotIndex": "Zero-based position of a snapshot in the supplied microstructure array.",
}
