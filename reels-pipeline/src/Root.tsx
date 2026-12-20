import React from 'react';
import {Composition} from 'remotion';
import {Reel} from './Reel';
import {FPS, totalFrames, ReelProps} from './types';
import demo from '../examples/demo.json';

// Public dummy composition so a fresh clone builds. Register your own
// private manuscripts here locally; do not commit real manuscripts.
export const Root: React.FC = () => (
  <>
    <Composition id="demo" component={Reel} durationInFrames={totalFrames(demo as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={demo as ReelProps} />
    <Composition id="studio-project" component={Reel} durationInFrames={totalFrames(demo as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={demo as ReelProps}
      calculateMetadata={({props}) => ({durationInFrames: totalFrames(props)})} />
  </>
);
