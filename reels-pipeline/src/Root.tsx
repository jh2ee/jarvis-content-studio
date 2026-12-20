import React from 'react';
import {Composition} from 'remotion';
import {Reel} from './Reel';
import {FPS, totalFrames, ReelProps} from './types';
import ram from '../examples/ram.json';
import pension from '../examples/pension.json';
import ramV6 from '../examples/ram-v6.json';
import pensionV6 from '../examples/pension-v6.json';
import ramV7 from '../examples/ram-v7.json';
import ramV8 from '../examples/ram-v8.json';
import gridDemo from '../examples/grid-demo.json';
import pensionV7 from '../examples/pension-v7.json';
import pensionV8 from '../examples/pension-v8.json';
import verifyS4 from '../examples/verify-s4.json';
import gridGrammar from '../examples/grid-grammar.json';

export const Root: React.FC = () => (
  <>
    <Composition id="ram" component={Reel} durationInFrames={totalFrames(ram as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={ram as ReelProps} />
    <Composition id="pension" component={Reel} durationInFrames={totalFrames(pension as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={pension as ReelProps} />
    <Composition id="ram-v6" component={Reel} durationInFrames={totalFrames(ramV6 as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={ramV6 as ReelProps} />
    <Composition id="pension-v6" component={Reel} durationInFrames={totalFrames(pensionV6 as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={pensionV6 as ReelProps} />
    <Composition id="ram-v7" component={Reel} durationInFrames={totalFrames(ramV7 as unknown as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={ramV7 as unknown as ReelProps} />
    <Composition id="ram-v8" component={Reel} durationInFrames={totalFrames(ramV8 as unknown as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={ramV8 as unknown as ReelProps} />
    <Composition id="pension-v7" component={Reel} durationInFrames={totalFrames(pensionV7 as unknown as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={pensionV7 as unknown as ReelProps} />
    <Composition id="pension-v8" component={Reel} durationInFrames={totalFrames(pensionV8 as unknown as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={pensionV8 as unknown as ReelProps} />
    <Composition id="verify-s4" component={Reel} durationInFrames={totalFrames(verifyS4 as unknown as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={verifyS4 as unknown as ReelProps} />
    <Composition id="grid-grammar" component={Reel} durationInFrames={totalFrames(gridGrammar as unknown as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={gridGrammar as unknown as ReelProps} />
    <Composition id="grid-demo" component={Reel} durationInFrames={totalFrames(gridDemo as unknown as ReelProps)}
      fps={FPS} width={1080} height={1920} defaultProps={gridDemo as unknown as ReelProps} />
  </>
);
