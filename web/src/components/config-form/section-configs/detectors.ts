import type { SectionConfigOverrides } from "./types";

const detectorHiddenFields = [
  "*.model.labelmap",
  "*.model.attributes_map",
  "*.model",
];

const detectors: SectionConfigOverrides = {
  base: {
    sectionDocs: "/configuration/object_detectors",
    fieldOrder: [],
    advancedFields: [],
    hiddenFields: detectorHiddenFields,
    uiSchema: {
      "ui:field": "DetectorHardwareField",
      "ui:options": {
        multiInstanceTypes: ["cpu", "onnx", "openvino", "edgetpu"],
        typeOrder: ["onnx", "openvino", "edgetpu"],
        hiddenByType: {},
        hiddenFields: [...detectorHiddenFields, "*.model_path"],
      },
    },
  },
};

export default detectors;
