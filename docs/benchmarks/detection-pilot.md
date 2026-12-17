# Detection quality pilot

The pilot compared ways to recover weak detections while preserving CPU headroom. It used the same SSD TFLite detector for the main comparisons. The tested implementation is commit `a74174803ccf`. [Detection changes](https://github.com/kzkvv/heisencam/pull/14)

## Person detection

The main replay set contained seven clips with a labeled target and eight difficult negative clips. A positive clip counted if its target was confirmed. A negative clip counted as false if it produced a false track. All variants used the same clips. These are counts of clips, with separate track checks for clips containing more than one person.

| Confirmation rule | Positive clips matched | Negative clips with false tracks |
| --- | ---: | ---: |
| Median score ≥ 0.70 | 3/7 | 1/8 |
| Median score ≥ 0.60 | 6/7 | 4/8 |
| Median score ≥ 0.50 | 7/7 | 5/8 |
| Median ≥ 0.70 with large, wide box filter | 3/7 | 0/8 |
| Median ≥ 0.60 with box filter | 6/7 | 2/8 |
| Median ≥ 0.50 with box filter | 7/7 | 2/8 |
| Median ≥ 0.70 or movement-backed confirmation at 0.60, with box filter | **5/7** | **0/8** |

The combined rule confirmed two simultaneous people in each of two clips. It still missed one partially occluded person and one person pushing a baby carriage. The shape rule rejected a box when it covered at least 20% of the frame and its width was at least 0.95 times its height. The movement rule used three fresh detections at or above 0.60 within two seconds, a median track score of at least 0.60, and consistent displacement. Both rules use the existing detector output.

Alternatives on the same core set showed different costs. A pixel-change check at a 0.50 median with the box filter matched 5/7 and 0/8, with earlier confirmation for some tracks. A stationary box consistency rule recovered the baby carriage case. Adding scene-specific suppression left it at 6/7 and 1/8, with transfer to new scenes still untested. Track stitching found zero eligible pairs in 26 clips, so its effect on actual track breaks remains unknown.

On a further ten positive scenes, shadow evaluation moved the score against the original region annotations from 9/10 to 10/10. The extra match against those annotations was an earlier confirmation of the same person. A separate manual audit of the full available passes and 11 shadow candidates found three people left unconfirmed by the baseline and eight confirmed by the baseline later. These use different units and matching criteria. The pilot did not measure duplicate saved Review items on a continuous annotated stream.

## Vehicle detection

In a seven-clip threshold sweep, lowering the median from 0.70 to 0.65 increased matches against preset regions from 4/7 to 6/7. Both thresholds had 0/3 false controls and processed 1,870 model calls. Lower thresholds of 0.60 and 0.50 gave the same scene counts as 0.65. A second scoring pass that followed the intended vehicle through the full clip found 5/7 to 7/7 in the original sampling phase and 6/7 to 7/7 in the shifted phase. A match can occur outside the initial region, so neither region counts nor generic car presence substitute for matching the intended vehicle.

## Throughput and decoding

| Combined profile, FPS targets | Model calls on the 15-clip replay | Person matches and false clips |
| --- | ---: | --- |
| 5 / 5 | 5,357 | 5/7 and 0/8 |
| 5 / 6 | 5,647 | 5/7 and 0/8 |

The higher frame rate added 5.4% more model calls on this replay. A separate two-stream Docker stress test with a 2-CPU quota sustained 6 FPS per stream, while an 8 FPS target dropped 0.5 and 0.8 frames per second. At 1.5 CPUs, both streams dropped frames even at 5 FPS. These measurements describe the tested replay workload and quotas.

An isolated Intel HEVC comparison used three eight-second repeats per configuration. At 5 FPS, VAAPI reduced median FFmpeg CPU time by approximately 67% and 72% across the two sources. In separate frame comparison runs, 30 of 30 hashes matched the software decode on each source, for 60 of 60 matches in total. One live stream later hit two hardware decode failures, so the pilot used software decoding for that stream at 5 FPS and VAAPI for the other at 6 FPS. During two 11-second live samples, software FFmpeg used 37–39% of one core and VAAPI FFmpeg used 12–13%. Both streams met their target and reported zero skipped frames during those windows. The host was at 49–52% CPU during low activity. Peak load under simultaneous motion remains unmeasured by those samples.

## Interpretation

The movement-backed rule with the shape filter was the best fit for this pilot's false-alert budget. A lower global median recovered more clips at the cost of more false tracks. Keep the 0.65 vehicle threshold under observation and measure the next comparison on continuously annotated footage. Count distinct passes, time to confirmation, false alerts, duplicate Review items, and skipped frames under simultaneous motion. The curated clips and short live windows are insufficient to estimate field-wide recall or peak CPU.
