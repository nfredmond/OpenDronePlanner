/** Minimal local navigation records. Only the active capture loads media and field details. */
export type CaptureEntry={
 id:string;name:string;created:string;client:string;operator:string;missionName:string;
 fileCount:number;photoCount:number;cameraDates:string[];mapCount:number|null;mapDates:string[];
 folder?:string;practice:boolean;observationCount:number|null;
 runs:{id:string;status:string;progress?:number|null;assets?:string[]}[];
};
export type CaptureIndex={entries:CaptureEntry[];unavailable:number;deleted:number};
export function dateLabel(c:CaptureEntry){
 if(c.cameraDates.length)return c.cameraDates.join(' – ');
 if(c.mapDates.length)return c.mapDates.at(-1)!;
 return new Date(c.created).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'});
}

export function captureLabels(entries:CaptureEntry[]){
 const labels=entries.map(c=>[c.name,c.client,dateLabel(c)].filter(Boolean).join(' · '));
 const seen=new Set<string>(),duplicates=new Set<string>();
 for(const label of labels){
   if(seen.has(label))duplicates.add(label);
   seen.add(label);
 }
 return entries.map((c,i)=>({label:labels[i],suffix:duplicates.has(labels[i])?' · '+c.id.slice(0,8):''}));
}

export function captureOptions(entries:CaptureEntry[]):[string,string][]{
 const labels=captureLabels(entries);
 return entries.map((c,i)=>[c.id,labels[i].label+labels[i].suffix]);
}
