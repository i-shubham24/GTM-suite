import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { computeDurationSec, FORMATS } from "./layout";
import { MainVideo } from "./MainVideo";
import { DEFAULT_PROPS, FormatId, FPS, VideoProps } from "./types";

const calculateMetadata: CalculateMetadataFunction<VideoProps> = ({ props }) => ({
  durationInFrames: Math.max(1, Math.ceil(computeDurationSec(props) * FPS)),
  fps: FPS,
});

const makeComponent = (format: FormatId): React.FC<VideoProps> => {
  const Comp: React.FC<VideoProps> = (props) => <MainVideo {...props} format={format} />;
  Comp.displayName = `MainVideo_${format}`;
  return Comp;
};

const Vertical = makeComponent("Vertical916");
const Square = makeComponent("Square11");
const Landscape = makeComponent("Landscape169");

export const COMPOSITION_IDS: FormatId[] = ["Vertical916", "Square11", "Landscape169"];

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="Vertical916"
      component={Vertical}
      width={FORMATS.Vertical916.width}
      height={FORMATS.Vertical916.height}
      fps={FPS}
      durationInFrames={300}
      defaultProps={DEFAULT_PROPS}
      calculateMetadata={calculateMetadata}
    />
    <Composition
      id="Square11"
      component={Square}
      width={FORMATS.Square11.width}
      height={FORMATS.Square11.height}
      fps={FPS}
      durationInFrames={300}
      defaultProps={DEFAULT_PROPS}
      calculateMetadata={calculateMetadata}
    />
    <Composition
      id="Landscape169"
      component={Landscape}
      width={FORMATS.Landscape169.width}
      height={FORMATS.Landscape169.height}
      fps={FPS}
      durationInFrames={300}
      defaultProps={DEFAULT_PROPS}
      calculateMetadata={calculateMetadata}
    />
  </>
);
