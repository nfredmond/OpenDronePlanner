/** Synthetic arithmetic and file checks only. Never send test data to a controller. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { backup, blank, checkPlan, desktopDraft, estimate, fromFile, limits, metricBoundary, readOutline } from '../src/survey.ts';
import { direct } from '../src/visits.ts';

const sample = overrides => ({...blank(),name:'Synthetic training plot',...overrides});
const corners = [[-121,39],[-120.998,39],[-120.998,39.001],[-120.9997,39.0012]];
const ring = [...corners,corners[0]];
const polygon = {type:'Polygon',coordinates:[ring]};
const feature = {type:'Feature',geometry:polygon,properties:{name:'Synthetic'}};
function geographic(pairs) {
  return pairs.map(([x,y])=>{
    const p=direct({longitude:12,latitude:-37},x,y);
    return [p.longitude,p.latitude];
  });
}

test('exact strip and step multiples survive reversing a rectangular grid',()=>{
  const plan=sample({camera:'custom',width:100,depth:60,height:50,
    sensorWidth:12,sensorHeight:8,focalLength:10,front:50,side:50});
  for(const angle of [0,180]){
    const m=estimate({...plan,angle});
    assert.deepEqual(m.gaps,[30]);
    assert.deepEqual(m.legs.map(l=>l.steps),[5,5]);
    assert.equal(m.shots,12);
    assert.equal(m.length,200);
    const cross=estimate({...plan,angle,crosshatch:true});
    assert.equal(cross.shots,28);
    assert.equal(cross.length,440);
  }
  // Tolerance must not discard a real increase beyond a multiple.
  assert.equal(estimate({...plan,depth:60.00001}).legs.length,3);
  assert.equal(estimate({...plan,width:100.00001}).shots,14);
});

test('timed overlap and stop-and-shoot spacing are distinct checks',()=>{
  const m=estimate(sample({speed:6.2}));
  assert.equal(m.minStep,12);
  assert.equal(m.step,12.4);
  assert.ok(m.step>m.minStep && m.step<m.maxStep);
  assert.equal(m.timedOverlapMet,true);
  assert.equal(estimate(sample({speed:6.3})).timedOverlapMet,false);
  const highRes=sample({camera:'mini48',interval:.5,boundary:corners});
  assert.equal(estimate(highRes).interval,5);
  assert.equal(desktopDraft(highRes).settings.interval,5);
  assert.equal(estimate({...highRes,interval:7}).interval,7);
  assert.equal(estimate(highRes).gsd,estimate(sample()).gsd/2);
  assert.equal(estimate(sample()).nearLimit,false);
});

test('a narrow synthetic U near 10,000 photos flags unmodeled connector points',()=>{
  const boundary=geographic([[0,0],[100,0],[100,995],[70,995],[70,20],[30,20],[30,995],[0,995]]);
  const p=sample({boundary,camera:'custom',sensorWidth:12,sensorHeight:16,focalLength:10,
    height:10,side:90,front:50});
  const m=estimate(p);
  assert.ok(m.shots>8000 && m.shots<=10000);
  assert.ok(m.legs.length>1500);
  assert.ok(m.nearLimit);
  assert.match(desktopDraft(p).importNotes.join(' '),/splitting/);
  assert.throws(()=>estimate({...p,front:75}),/10,000/);
  assert.throws(()=>estimate({...p,side:95}),/1,000/);
});

test('web backup round trips and desktop export carries only an outline and planning settings',()=>{
  const p=sample({name:'  Synthetic 山 / Lot B  ',boundary:corners,crosshatch:true,angle:30});
  const recovered=fromFile(backup(p));
  assert.deepEqual(recovered,{...p,name:p.name.trim()});
  assert.throws(()=>desktopDraft(sample()),/boundary/);
  const output=desktopDraft(recovered);
  assert.equal(output.profile,null);
  assert.equal(output.home,null);
  assert.deepEqual(output.points,[]);
  assert.deepEqual(output.shapes,[{kind:'area',coords:corners}]);
  assert.equal(output.settings.terrain,false);
  assert.equal(output.settings.autoAngle,false);
  assert.equal(output.settings.crosshatch,true);
  assert.equal(output.heightMode,'relativeToStartPoint');
  assert.throws(()=>fromFile(JSON.stringify(output)),/web draft/);
  assert.throws(()=>fromFile('corrupt'),/JSON/);
  assert.throws(()=>fromFile(JSON.stringify({format:'other',plan:p})),/web draft/);
  output.shapes[0].coords[0][0]=1;
  assert.equal(recovered.boundary[0][0],-121);
});

test('one WGS 84 GeoJSON polygon only, retaining every valid corner',()=>{
  for(const input of [polygon,feature,{type:'FeatureCollection',features:[feature]}])
    assert.deepEqual(readOutline(input),corners);
  for(const input of [null,{}, {...polygon,crs:'local'}, {...feature,properties:{role:'exclusion'}},
    {...polygon,coordinates:[ring,ring]}, {...polygon,coordinates:[corners]},
    {...polygon,coordinates:[ring.map(pt=>[...pt,120])]}, {...polygon,type:'MultiPolygon'},
    {type:'FeatureCollection',features:[feature,feature]}])assert.throws(()=>readOutline(input));
  assert.throws(()=>metricBoundary([corners[0],corners[2],corners[1],corners[3]]),/crosses/);
  assert.throws(()=>metricBoundary([...corners,corners[0]]));
  assert.throws(()=>metricBoundary(geographic([[0,0],[0,.04],[14,4]])),/5 cm/);
  assert.throws(()=>metricBoundary(geographic([[0,0],[0,.1],[.1,.1]])),/1 m/);
  assert.throws(()=>metricBoundary(geographic([[0,0],[5001,0],[0,15]])),/5 km/);
  assert.throws(()=>metricBoundary([[179.999,1],[-179.999,1],[179.998,1.001]]),/date line/);
  assert.throws(()=>metricBoundary([[0,85.1],[1,0],[0,0]]),/WGS/);
});

test('rejects unknown properties, nonfinite values and invalid settings',()=>{
  for(const bad of [null,[],{},sample({name:'  '}),sample({name:'a\nb'}),sample({name:'n'.repeat(81)}),
    sample({profile:'x'}),sample({camera:'constructor'}),sample({camera:'__proto__'}),
    sample({imageWidth:300.5}),sample({boundary:null}),sample({crosshatch:1})])
    assert.throws(()=>checkPlan(bad));
  for(const [key,[lo,hi]] of Object.entries(limits)){
    for(const value of [lo-.01,hi+.01,false,'10',null,Infinity,NaN])
      assert.throws(()=>checkPlan(sample({[key]:value})),undefined,key);
    for(const value of [lo,hi])assert.equal(checkPlan(sample({[key]:value}))[key],value);
  }
});
