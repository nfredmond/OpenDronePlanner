import { readFileSync } from 'node:fs';
import { blank, desktopDraft, estimate } from '../src/survey.ts';

const inputs=JSON.parse(readFileSync(0,'utf8'));
const results=inputs.map(values=>{
  const p={...blank(),...values};
  const {area,gsd,interval,maxStep,maxSpacing,legs,shots,length,blur,targetPx,limit,timedOverlapMet}=estimate(p);
  return {project:desktopDraft(p),area,gsd,interval,maxStep,maxSpacing,shots,length,blur,targetPx,limit,timedOverlapMet,
    frames:legs.flatMap(({start,end,steps})=>Array.from({length:steps+1},(_,i)=>
      start.map((x,k)=>x+(end[k]-x)*i/steps)))};
});
process.stdout.write(JSON.stringify(results));
