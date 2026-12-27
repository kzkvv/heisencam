from typing import Any, Literal

from pydantic import Field, PrivateAttr, field_serializer, field_validator

from ..base import FrigateBaseModel
from .mask import ObjectMaskConfig

__all__ = ["ObjectConfig", "GenAIObjectConfig", "FilterConfig"]


DEFAULT_TRACKED_OBJECTS = ["person"]


class FreshConfirmationMotionConfig(FrigateBaseModel):
    min_score: float = Field(ge=0, le=1, title="Minimum score with movement")
    min_strong_hits: int | None = Field(
        default=None,
        ge=2,
        title="Strong observations without displacement",
        description="Optionally accept this many fresh observations at or above the label threshold without requiring displacement. The time window, minimum span and median score floor still apply.",
    )
    min_span_seconds: float = Field(
        default=0.39, ge=0, allow_inf_nan=False, title="Minimum observation span"
    )
    min_displacement_px: float = Field(
        default=12,
        ge=0,
        allow_inf_nan=False,
        title="Minimum bottom-center displacement",
    )
    min_displacement_height_ratio: float = Field(
        default=0.25,
        ge=0,
        allow_inf_nan=False,
        title="Displacement relative to box height",
    )
    min_path_efficiency: float = Field(
        default=0.65, gt=0, le=1, title="Minimum net-to-total displacement ratio"
    )


class FreshConfirmationConfig(FrigateBaseModel):
    mode: Literal["off", "shadow", "enabled"] = Field(
        default="off",
        title="Fresh confirmation mode",
        description="Leave off to use the standard rule. Shadow logs additional matches at track end. Enabled allows fresh observations to confirm tracks.",
    )
    min_hits: int = Field(
        default=2,
        ge=2,
        title="Minimum fresh observations",
        description="Required number of distinct detector frames. With movement validation, this count applies to observations that meet the movement score floor.",
    )
    window_seconds: float = Field(
        default=2.0,
        gt=0,
        allow_inf_nan=False,
        title="Fresh confirmation window",
        description="Maximum time in seconds between the first and last qualifying detector observations.",
    )
    max_frame_area: float | None = Field(
        default=None,
        gt=0,
        le=1,
        title="Maximum frame fraction for fresh observations",
        description="Only count boxes up to this fraction of the detection frame toward fresh confirmation. Standard median confirmation still applies to larger boxes.",
    )
    motion: FreshConfirmationMotionConfig | None = Field(
        default=None,
        title="Movement validation",
        description="Confirm weak tracks with consistent movement and a separate score floor. Optionally accept repeated strong observations without displacement.",
    )


class WideBoxFilterConfig(FrigateBaseModel):
    min_frame_area: float = Field(
        gt=0, le=1, title="Minimum fraction of frame covered by a rejected box"
    )
    min_aspect_ratio: float = Field(
        gt=0,
        allow_inf_nan=False,
        title="Minimum width-to-height ratio of a rejected box",
    )


class FilterConfig(FrigateBaseModel):
    min_area: int | float = Field(
        default=0,
        title="Minimum object area",
        description="Minimum bounding box area (pixels or percentage) required for this object type. Can be pixels (int) or percentage (float between 0.000001 and 0.99).",
    )
    min_confirmation_area: int | float = Field(
        default=0,
        ge=0,
        allow_inf_nan=False,
        title="Minimum confirmation area",
        description="Require a new detection of this size to confirm a track or enter a zone. Smaller boxes can still be tracked. Use pixels or a fraction of the frame. Zero disables this check.",
    )
    max_confirmation_area: int | float = Field(
        default=0,
        ge=0,
        allow_inf_nan=False,
        title="Maximum confirmation area",
        description="Require a fresh detection at or below this area to confirm a track or enter a zone. Larger boxes can still be tracked. Use pixels or a fraction of the frame. Zero disables this check.",
    )
    max_area: int | float = Field(
        default=24000000,
        title="Maximum object area",
        description="Maximum bounding box area (pixels or percentage) allowed for this object type. Can be pixels (int) or percentage (float between 0.000001 and 0.99).",
    )
    min_ratio: float = Field(
        default=0,
        title="Minimum aspect ratio",
        description="Minimum width/height ratio required for the bounding box to qualify.",
    )
    max_ratio: float = Field(
        default=24000000,
        title="Maximum aspect ratio",
        description="Maximum width/height ratio allowed for the bounding box to qualify.",
    )
    wide_box_filter: WideBoxFilterConfig | None = Field(
        default=None,
        title="Large wide boxes",
        description="Reject bounding boxes only when both the area and aspect ratio reach these limits.",
    )
    threshold: float = Field(
        default=0.7,
        title="Confidence threshold",
        description="Minimum median track score for standard confirmation.",
    )
    min_score: float = Field(
        default=0.5,
        title="Minimum confidence",
        description="Minimum single-frame detection confidence required for the object to be counted.",
    )
    mask: dict[str, ObjectMaskConfig | None] = Field(
        default_factory=dict,
        title="Filter mask",
        description="Polygon coordinates defining where this filter applies within the frame.",
    )
    raw_mask: dict[str, ObjectMaskConfig | None] = Field(
        default_factory=dict, exclude=True
    )

    @field_serializer("mask", when_used="json")
    def serialize_mask(self, value: Any, info):
        if self.raw_mask:
            return self.raw_mask
        return value

    @field_serializer("raw_mask", when_used="json")
    def serialize_raw_mask(self, value: Any, info):
        return None


class GenAIObjectTriggerConfig(FrigateBaseModel):
    tracked_object_end: bool = Field(
        default=True,
        title="Send on end",
        description="Send a request to GenAI when the tracked object ends.",
    )
    after_significant_updates: int | None = Field(
        default=None,
        title="Early GenAI trigger",
        description="Send a request to GenAI after a specified number of significant updates for the tracked object.",
        ge=1,
    )


class GenAIObjectConfig(FrigateBaseModel):
    enabled: bool = Field(
        default=False,
        title="Enable GenAI",
        description="Enable GenAI generation of descriptions for tracked objects by default.",
    )
    use_snapshot: bool = Field(
        default=False,
        title="Use snapshots",
        description="Use object snapshots instead of thumbnails for GenAI description generation.",
    )
    prompt: str = Field(
        default="Analyze the sequence of images containing the {label}. Focus on the likely intent or behavior of the {label} based on its actions and movement, rather than describing its appearance or the surroundings. Consider what the {label} is doing, why, and what it might do next.",
        title="Caption prompt",
        description="Default prompt template used when generating descriptions with GenAI.",
    )
    object_prompts: dict[str, str] = Field(
        default_factory=dict,
        title="Object prompts",
        description="Per-object prompts to customize GenAI outputs for specific labels.",
    )

    objects: str | list[str] = Field(
        default_factory=list,
        title="GenAI objects",
        description="List of object labels to send to GenAI by default.",
    )
    required_zones: str | list[str] = Field(
        default_factory=list,
        title="Required zones",
        description="Zones that must be entered for objects to qualify for GenAI description generation.",
    )
    debug_save_thumbnails: bool = Field(
        default=False,
        title="Save thumbnails",
        description="Save thumbnails sent to GenAI for debugging and review.",
    )
    send_triggers: GenAIObjectTriggerConfig = Field(
        default_factory=GenAIObjectTriggerConfig,
        title="GenAI triggers",
        description="Defines when frames should be sent to GenAI (on end, after updates, etc.).",
    )
    enabled_in_config: bool | None = Field(
        default=None,
        title="Original GenAI state",
        description="Indicates whether GenAI was enabled in the original static config.",
    )

    @field_validator("required_zones", mode="before")
    @classmethod
    def validate_required_zones(cls, v):
        if isinstance(v, str) and "," not in v:
            return [v]

        return v


class ObjectConfig(FrigateBaseModel):
    track: list[str] = Field(
        default=DEFAULT_TRACKED_OBJECTS,
        title="Objects to track",
        description="List of object labels to track for all cameras; can be overridden per-camera.",
    )
    filters: dict[str, FilterConfig] = Field(
        default_factory=dict,
        title="Object filters",
        description="Filters applied to detected objects to reduce false positives (area, ratio, confidence).",
    )
    fresh_confirmation: dict[str, FreshConfirmationConfig] = Field(
        default_factory=dict,
        title="Fresh track confirmation",
        description="Optional confirmation rules by object label, based on recent detector observations.",
    )
    mask: dict[str, ObjectMaskConfig | None] = Field(
        default_factory=dict,
        title="Object mask",
        description="Mask polygon used to prevent object detection in specified areas.",
    )
    raw_mask: dict[str, ObjectMaskConfig | None] = Field(
        default_factory=dict, exclude=True
    )
    genai: GenAIObjectConfig = Field(
        default_factory=GenAIObjectConfig,
        title="GenAI object config",
        description="GenAI options for describing tracked objects and sending frames for generation.",
    )
    _all_objects: list[str] = PrivateAttr()

    @property
    def all_objects(self) -> list[str]:
        return self._all_objects

    def parse_all_objects(self, cameras):
        if "_all_objects" in self:
            return

        # get list of unique enabled labels for tracking
        enabled_labels = set(self.track)

        for camera in cameras.values():
            enabled_labels.update(camera.objects.track)

        self._all_objects = list(enabled_labels)

    @field_serializer("mask", when_used="json")
    def serialize_mask(self, value: Any, info):
        if self.raw_mask:
            return self.raw_mask
        return value

    @field_serializer("raw_mask", when_used="json")
    def serialize_raw_mask(self, value: Any, info):
        return None
