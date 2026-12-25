"""SolidWorks COM API automation and parametric 3D modeling tools for Opto3D."""

from opto3d.cad.part_builder import ModelVerification, ParametricPartBuilder
from opto3d.cad.sw_constants import deg_to_rad, m3_to_mm3, m_to_mm, mm_to_m
from opto3d.cad.sw_session import SolidWorksError, SolidWorksInfo, SolidWorksSession

__all__ = [
    "ModelVerification",
    "ParametricPartBuilder",
    "SolidWorksError",
    "SolidWorksInfo",
    "SolidWorksSession",
    "deg_to_rad",
    "m3_to_mm3",
    "m_to_mm",
    "mm_to_m",
]
