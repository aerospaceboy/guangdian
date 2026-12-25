"""SolidWorks API enum constants and strict SI <-> millimeter unit conversion helpers.

IMPORTANT:
SolidWorks COM API ALWAYS uses SI base units internally:
- Length : meters (m)
- Angle  : radians (rad)
- Volume : cubic meters (m^3)
"""

from __future__ import annotations

import math

# swDocumentTypes_e
SW_DOC_NONE = 0
SW_DOC_PART = 1
SW_DOC_ASSEMBLY = 2
SW_DOC_DRAWING = 3

# swUserPreferenceStringValue_e
SW_DEFAULT_TEMPLATE_PART = 8
SW_DEFAULT_TEMPLATE_ASSEMBLY = 9
SW_DEFAULT_TEMPLATE_DRAWING = 10

# swUserPreferenceIntegerValue_e (verified from SolidWorks 2024 swconst.tlb)
SW_UNITS_LINEAR = 47  # swUnitsLinear
SW_STL_QUALITY = 78  # swSTLQuality
SW_STL_QUALITY_FINE = 2  # swconst.tlb (2024): 1 = Coarse, 2 = Fine
SW_EXPORT_STL_UNITS = 211  # swExportStlUnits
SW_LENGTH_UNIT_MM = 0  # swLengthUnit_e.swMM

# swUserPreferenceToggle_e (verified from SolidWorks 2024 swconst.tlb)
SW_STL_BINARY_FORMAT = 69  # swSTLBinaryFormat
SW_STL_SHOW_INFO_ON_SAVE = 70  # swSTLShowInfoOnSave
SW_STL_DONT_TRANSLATE_POSITIVE = 71

# swEndConditions_e
SW_END_COND_BLIND = 0
SW_END_COND_THROUGH_ALL = 1
SW_END_COND_THROUGH_ALL_BOTH = 9

# swBodyType_e
SW_SOLID_BODY = 0

# swOpenDocOptions_e
SW_OPEN_DOC_SILENT = 1
SW_OPEN_DOC_READONLY = 2

# swSaveAsVersion_e & swSaveAsOptions_e
SW_SAVE_AS_CURRENT_VERSION = 0
SW_SAVE_AS_SILENT = 1

# swSimpleFilletType_e / swFeatureFilletOptions_e (verified from swconst.tlb)
SW_FILLET_CONSTANT_RADIUS = 0  # swConstRadiusFillet
SW_FILLET_OPT_PROPAGATE = 1  # swFeatureFilletPropagate
SW_FILLET_OPT_UNIFORM_RADIUS = 2  # swFeatureFilletUniformRadius
SW_FILLET_OPT_KEEP_FEATURES = 128  # swFeatureFilletKeepFeatures

# swFeatureChamferOption_e & swChamferType_e (verified from swconst.tlb)
SW_CHAMFER_OPT_TANGENT_PROPAGATION = 4  # swFeatureChamferTangentPropagation
SW_CHAMFER_OPT_KEEP_FEATURE = 2  # swFeatureChamferKeepFeature
SW_CHAMFER_ANGLE_DISTANCE = 1  # swChamferAngleDistance
SW_CHAMFER_DISTANCE_DISTANCE = 2  # swChamferDistanceDistance
SW_CHAMFER_EQUAL_DISTANCE = 16  # swChamferEqualDistance

# swRefPlaneReferenceConstraints_e
SW_REF_PLANE_CONSTRAINT_DISTANCE = 8
SW_REF_PLANE_CONSTRAINT_FLIP = 256


def mm_to_m(mm: float) -> float:
    """Convert millimeters to SolidWorks internal meters."""
    return float(mm) * 1e-3


def m_to_mm(meters: float) -> float:
    """Convert SolidWorks internal meters to millimeters."""
    return float(meters) * 1e3


def m3_to_mm3(cubic_meters: float) -> float:
    """Convert cubic meters to cubic millimeters."""
    return float(cubic_meters) * 1e9


def deg_to_rad(degrees: float) -> float:
    """Convert degrees to radians."""
    return math.radians(float(degrees))
