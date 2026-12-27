---
id: object_filters
title: Filters
---

import ConfigTabs from "@site/src/components/ConfigTabs";
import TabItem from "@theme/TabItem";
import NavPath from "@site/src/components/NavPath";

There are several types of object filters that can be used to reduce [false positive](../frigate/glossary.md#false-positive) rates.

## Object Scores

The detector reports a score for each box. The tracker ignores boxes below `min_score`. Standard confirmation compares the median of up to ten recent track scores with `threshold`. A missed observation adds a zero. Reusing a cached box adds no new score.

For example, consider an unconfirmed track with a score history of 0.62, 0.74 and 0.68. Set `min_score` to 0.60 and `threshold` to 0.75. With fresh confirmation off, the next six frames produce these results.

| Frame | Observation                            | Score added | Median | Confirmed |
| ----- | -------------------------------------- | ----------- | ------ | --------- |
| 1     | New box                                | 0.82        | 0.71   | No        |
| 2     | Only box scores 0.55, below the filter | 0.00        | 0.68   | No        |
| 3     | Cached box                             | None        | 0.68   | No        |
| 4     | New box                                | 0.90        | 0.71   | No        |
| 5     | New box                                | 0.87        | 0.74   | No        |
| 6     | New box                                | 0.86        | 0.78   | Yes       |

The tracking details show three different scores.

- **Score** is the detector score for a single frame.
- **Computed Score** is the current median.
- **Top Score** is the highest computed score reached during the track.

### Minimum Score

Any detection below `min_score` will be immediately thrown out and never tracked because it is considered a false positive. If `min_score` is too low then false positives may be detected and tracked which can confuse the object tracker and may lead to wasted resources. If `min_score` is too high then lower scoring true positives like objects that are further away or partially occluded may be thrown out which can also confuse the tracker and cause valid tracked objects to be lost or disjointed.

### Threshold

Standard confirmation occurs when the computed score reaches or exceeds `threshold`. A confirmed track stays confirmed even if later frames have lower scores. A lower threshold can admit false positives, while a higher one can miss distant or partially obscured subjects. The optional [fresh confirmation rule](#fresh-track-confirmation) can also confirm a track.

## Configuring Object Scores

<ConfigTabs>
<TabItem value="ui">

Navigate to <NavPath path="Settings > Global configuration > Objects" /> to set score filters globally.

| Field                                              | Description                                                      |
| -------------------------------------------------- | ---------------------------------------------------------------- |
| **Object filters > Person > Minimum confidence**   | Minimum score for a single detection to initiate tracking        |
| **Object filters > Person > Confidence threshold** | Minimum computed (median) score to be considered a true positive |

To override score filters for a specific camera, navigate to <NavPath path="Settings > Camera configuration > Objects" /> and select the camera.

</TabItem>
<TabItem value="yaml">

```yaml
objects:
  filters:
    person:
      min_score: 0.5
      threshold: 0.7
```

To override at the camera level:

```yaml
cameras:
  front_door:
    objects:
      filters:
        person:
          min_score: 0.5
          threshold: 0.7
```

</TabItem>
</ConfigTabs>

### Fresh track confirmation

`fresh_confirmation` adds an opt-in confirmation rule for one object label. A track can qualify when it receives enough distinct detector frames at or above the existing `threshold` within the configured time window. Cached detections, missed observations, and repeated timestamps do not count as new observations.

In <NavPath path="Settings > Camera configuration > Objects" />, open **Fresh track confirmation** and choose a tracked label. The same controls are available under global object settings.

Set `mode: shadow` to evaluate the rule with the current confirmation behavior. When a track ends, the camera log reports a shadow match if the standard rule left the track unconfirmed. Set `mode: enabled` to allow either rule to confirm a track. The default is `off`.

```yaml
cameras:
  front_door:
    objects:
      fresh_confirmation:
        person:
          mode: shadow
          min_hits: 2
          window_seconds: 2.0
```

This rule uses detector observations already collected for the track. The computed and top scores still use the standard score history, so a track confirmed by fresh observations can have a top score below `threshold`.

For movement-backed confirmation, set `motion.min_score` under the label in `fresh_confirmation`. That floor applies to each qualifying detector observation and the current median track score. The rule also requires the observations to span `motion.min_span_seconds` and the bottom center of the box to move by at least the larger of `motion.min_displacement_px` and `motion.min_displacement_height_ratio` times the median box height. The net displacement must be at least `motion.min_path_efficiency` times the total distance traveled. Use `mode: shadow` to evaluate these settings before enabling them.

#### Limit extra confirmations to small targets

Large, weak boxes over glare or fog can appear to move when the light changes. Set `max_frame_area` under `fresh_confirmation` for the affected label to restrict the additional rule to small boxes. For example, `max_frame_area: 0.02` counts observations covering at most 2% of the detection frame. The setting also limits strong observations and shadow matches. Larger boxes remain in the tracker and can still qualify through the standard median rule. Omit the limit to accept all sizes.

#### Subjects that pause or move slowly

A subject can stop behind a car or another obstacle while the detector continues to see it. To allow confirmation without the displacement and path checks, set `motion.min_strong_hits`. This optional count is independent of `min_hits`, which still controls the movement rule. Only fresh observations at or above both the label's `threshold` and `motion.min_score` count toward `min_strong_hits`. They must fit in the same `window_seconds` and span at least `min_span_seconds`. The current observation must also reach `threshold`, and the median must reach `motion.min_score`. Omitting `min_strong_hits` leaves the movement rule unchanged.

Start in shadow mode on one camera and check both real passages and stationary objects that the detector sometimes mislabels. The example uses existing detector results. It adds no model calls. The normal movement, zone and recording requirements for review items still apply.

```yaml
cameras:
  front_door:
    objects:
      filters:
        person:
          threshold: 0.7
      fresh_confirmation:
        person:
          mode: shadow
          min_hits: 3
          window_seconds: 2.0
          motion:
            min_score: 0.6
            min_strong_hits: 4
```

## Object Shape

False positives can also be reduced by filtering a detection based on its shape.

### Object Area

The detector discards boxes smaller than `min_area` or larger than `max_area` before tracking. Use an integer for pixels or a fraction of the detection frame, such as `0.01` for 1%.

To keep tracking a distant subject until it gets closer, set `min_confirmation_area` for that camera and label. Smaller boxes still contribute to the standard score history. First confirmation requires a fresh detection at or above the specified area. Only boxes that meet this limit can count toward [fresh confirmation](#fresh-track-confirmation), including in shadow mode. Once confirmed, a track stays confirmed as it moves away.

The default is `0` (disabled). This filter runs after tracking, so it can suppress alerts without saving detector work. Choose a value using the smallest real subjects in your recordings. A subject that stays below the limit for the entire track can be missed. Setting `min_confirmation_area` also affects standard confirmation while `fresh_confirmation` is in shadow mode.

In a zone filter, `min_confirmation_area` applies only to entry into that zone. Area, aspect ratio and location are checked on the same frame. A smaller box inside the zone does not by itself cause an exit.

### Object Proportions

`min_ratio` and `max_ratio` values are compared against a given detected object's width/height ratio (in pixels). If the ratio is outside this range, the object will be ignored as a false positive. This allows objects that are proportionally too short-and-wide (higher ratio) or too tall-and-narrow (smaller ratio) to be ignored.

Set `wide_box_filter.min_frame_area` and `wide_box_filter.min_aspect_ratio` under an object label in `objects.filters` to reject detections that are both large and wide. The filter rejects a detection before tracking when its fraction of the frame and its width-to-height ratio both reach the configured limits. Set it at camera scope when the false detections occur on a specific stream.

:::info

Conceptually, a ratio of 1 is a square, 0.5 is a "tall skinny" box, and 2 is a "wide flat" box. If `min_ratio` is 1.0, any object that is taller than it is wide will be ignored. Similarly, if `max_ratio` is 1.0, then any object that is wider than it is tall will be ignored.

:::

### Configuring Shape Filters

<ConfigTabs>
<TabItem value="ui">

Navigate to <NavPath path="Settings > Global configuration > Objects" /> to set shape filters globally.

| Field                                                   | Description                                                              |
| ------------------------------------------------------- | ------------------------------------------------------------------------ |
| **Object filters > Person > Minimum object area**       | Minimum bounding box area in pixels (or decimal for percentage of frame) |
| **Object filters > Person > Minimum confirmation area** | Smallest fresh box that can confirm a track                              |
| **Object filters > Person > Maximum object area**       | Maximum bounding box area in pixels (or decimal for percentage of frame) |
| **Object filters > Person > Minimum aspect ratio**      | Minimum width/height ratio of the bounding box                           |
| **Object filters > Person > Maximum aspect ratio**      | Maximum width/height ratio of the bounding box                           |

To override shape filters for a specific camera, navigate to <NavPath path="Settings > Camera configuration > Objects" /> and select the camera.

</TabItem>
<TabItem value="yaml">

```yaml
objects:
  filters:
    person:
      min_area: 5000
      max_area: 100000
      min_ratio: 0.5
      max_ratio: 2.0
```

To override at the camera level:

```yaml
cameras:
  front_door:
    objects:
      filters:
        person:
          min_area: 5000
          min_confirmation_area: 7500
          max_area: 100000
```

</TabItem>
</ConfigTabs>

## Other Tools

### Zones

[Required zones](./zones.md#restricting-alerts-and-detections-to-specific-zones) can be a great tool to reduce false positives that may be detected in the sky or other areas that are not of interest. The required zones will only create tracked objects for objects that enter the zone.

### Object Masks

[Object Filter Masks](./masks.md#object-filter-masks) are a last resort but can be useful when false positives are in the relatively same place but can not be filtered due to their size or shape. Object filter masks can be configured in <NavPath path="Settings > Camera configuration > Masks / Zones" />.
