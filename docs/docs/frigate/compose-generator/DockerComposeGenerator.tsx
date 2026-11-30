import React from "react";
import Admonition from "@theme/Admonition";
import { useActiveDocContext } from "@docusaurus/plugin-content-docs/client";
import { useReleaseMetadata } from "@site/src/components/Release";
import DeviceSelector from "./components/DeviceSelector";
import HardwareOptions from "./components/HardwareOptions";
import PortConfigSection from "./components/PortConfig";
import StoragePaths from "./components/StoragePaths";
import NvidiaGpuConfig from "./components/NvidiaGpuConfig";
import OtherOptions from "./components/OtherOptions";
import GeneratedOutput from "./components/GeneratedOutput";
import { useConfigGenerator } from "./hooks/useConfigGenerator";
import { needsLocalHardwareImage } from "./generator";
import styles from "./styles.module.css";

/**
 * Simple markdown-link-to-React renderer for help text.
 * Only supports [text](url) syntax — no nested brackets.
 */
function renderHelpText(text: string, versionPrefix: string): React.ReactNode {
  const parts = text.split(/(\[[^\]]+\]\([^)]+\))/g);
  return parts.map((part, i) => {
    const match = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (match) {
      const [, label, href] = match;
      const versionedHref = href.startsWith("/") && !href.startsWith("//")
        ? versionPrefix + href
        : href;
      return (
        <a key={i} href={versionedHref}>
          {label}
        </a>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

export default function DockerComposeGenerator() {
  const { image, ref } = useReleaseMetadata();
  const { activeVersion } = useActiveDocContext(undefined);
  const versionPrefix = (activeVersion?.path ?? "").replace(/\/$/, "");
  const {
    deviceId, device, hardwareEnabled,
    portEnabled,
    nvidiaGpuCount, nvidiaGpuDeviceId,
    configPath, mediaPath, rtspPassword, timezone, shmSize,
    shmSizeError, gpuDeviceIdError, configPathError, mediaPathError,
    hasAnyHardware, generatedYaml,
    selectDevice, toggleHardware, togglePort,
    handleShmSizeChange, handleConfigPathChange, handleMediaPathChange,
    handleNvidiaGpuCountChange, handleNvidiaGpuDeviceIdChange,
    setRtspPassword, setTimezone, isHardwareDisabled,
  } = useConfigGenerator(image, ref);

  return (
    <div className={styles.generator}>
      <div className={styles.card}>
        <DeviceSelector selectedId={deviceId} onSelect={selectDevice} />

        {needsLocalHardwareImage(device, image) && (
          <Admonition type="info" title="Hardware-specific build">
            This option builds HeisenCam from a compatible base image. Set
            <code>HEISENCAM_HARDWARE_BASE</code> to the matching 0.18.3 hardware
            variant, preferably pinned by digest, before running Compose.
          </Admonition>
        )}

        {device.helpText && (
          <Admonition type={device.helpType || "info"}>
            {renderHelpText(device.helpText, versionPrefix)}
          </Admonition>
        )}

        {device.needsNvidiaConfig && (
          <NvidiaGpuConfig
            gpuCount={nvidiaGpuCount}
            gpuDeviceId={nvidiaGpuDeviceId}
            gpuDeviceIdError={gpuDeviceIdError}
            onGpuCountChange={handleNvidiaGpuCountChange}
            onGpuDeviceIdChange={handleNvidiaGpuDeviceIdChange}
          />
        )}

        <HardwareOptions
          deviceId={deviceId}
          hardwareEnabled={hardwareEnabled}
          onToggle={toggleHardware}
          isDisabled={isHardwareDisabled}
        />

        <StoragePaths
          configPath={configPath}
          mediaPath={mediaPath}
          configPathError={configPathError}
          mediaPathError={mediaPathError}
          onConfigPathChange={handleConfigPathChange}
          onMediaPathChange={handleMediaPathChange}
        />

        <PortConfigSection
          portEnabled={portEnabled}
          onTogglePort={togglePort}
        />

        <OtherOptions
          rtspPassword={rtspPassword}
          timezone={timezone}
          shmSize={shmSize}
          shmSizeError={shmSizeError}
          onRtspPasswordChange={setRtspPassword}
          onTimezoneChange={setTimezone}
          onShmSizeChange={handleShmSizeChange}
        />

        <GeneratedOutput
          yaml={generatedYaml}
          configPath={configPath}
          mediaPath={mediaPath}
          hasAnyHardware={hasAnyHardware}
          deviceId={deviceId}
        />
      </div>
    </div>
  );
}
