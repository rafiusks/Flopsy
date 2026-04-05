/**
 * HardwareFooter — always-visible bottom status bar.
 *
 * Inspired by LM Studio's footer: GPU, VRAM, RAM, accelerator
 * always visible so you never forget what you're working with.
 */

import { HardwareProfile } from "../lib/api";
import { formatMB, acceleratorLabel, acceleratorColor } from "../lib/formatting";

interface Props {
  hardware: HardwareProfile | null;
  backendConnected: boolean;
}

export default function HardwareFooter({ hardware, backendConnected }: Props) {
  if (!backendConnected) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__item">
          <span className="hw-footer__dot hw-footer__dot--disconnected" />
          <span>Backend disconnected</span>
        </div>
      </footer>
    );
  }

  if (!hardware) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__item">
          <span className="hw-footer__dot hw-footer__dot--detecting" />
          <span>Detecting hardware...</span>
        </div>
      </footer>
    );
  }

  const acc = hardware.recommended_accelerator;
  const gpu = hardware.gpus[0];

  return (
    <footer className="hw-footer">
      {/* Connection status */}
      <div className="hw-footer__item">
        <span className="hw-footer__dot hw-footer__dot--connected" />
        <span>Connected</span>
      </div>

      <div className="hw-footer__separator" />

      {/* GPU — simple name */}
      <div className="hw-footer__item" title={`${formatMB(gpu?.vram_mb ?? 0)} memory | ${acceleratorLabel(acc)}`}>
        <span className="hw-footer__dot" style={{ backgroundColor: acceleratorColor(acc) }} />
        <span>{gpu ? gpu.name : "CPU only"}</span>
      </div>
    </footer>
  );
}
