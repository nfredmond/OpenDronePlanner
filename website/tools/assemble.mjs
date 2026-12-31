// Package only the static site. The local desktop session and backend must never ship here.
import { readFile, writeFile, copyFile, readdir, mkdir } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';

const site = fileURLToPath(new URL('..',import.meta.url));
const root = resolve(site, '..'), out = join(site, 'dist');
const read = name => readFile(join(root,name), 'utf8');
const hostname = 'opendroneplanner.vercel.app';
const expected = 'https://fzxxarlglgrukftcomhn.supabase.co';
const configured = process.env.VITE_SUPABASE_URL;
const key = process.env.VITE_SUPABASE_PUBLISHABLE_KEY;
if ((configured || key) && (!/^https:\/\/[a-z]{20}\.supabase\.co$/.test(configured??'') ||
    !/^sb_publishable_[A-Za-z0-9_-]+$/.test(key??''))) throw Error('Use the public project URL and publishable key together.');
if (process.env.ODP_PRODUCTION === '1' && configured !== expected) throw Error('Wrong project for production.');
const assets = {
  'river.webp':'website/public/river.webp',
  'relief.webp':'website/public/relief.webp',
  'synthetic-yard.jpg':'website/public/synthetic-yard.jpg',
  'synthetic-march.jpg':'website/public/synthetic-march.jpg',
  'yard-surfaces.bin':'website/public/yard-surfaces.bin',
  'desktop.webp':'website/public/desktop.webp',
  'icon.svg':'web/public/icon.svg',
  'guide.html':'docs/FIELD_GUIDE.html'
};
for(const [to,from] of Object.entries(assets)) await copyFile(join(root,from),join(out,to));
const logger = await read('web/src/phone-logger.html');
const match = logger.match(/<script>([\s\S]+?)<\/script>/);
if (!match || !logger.includes("connect-src 'none'")) throw Error('Check standalone phone logger privacy settings.');
// The hosted copy allows location only on this path and uses the same in-memory code.
await writeFile(join(out,'logger.js'),match[1]);
await writeFile(join(out,'logger.html'),logger.replace(match[0],'<script src="/logger.js"></script>')
  .replace("script-src 'unsafe-inline'","script-src 'self'")
  .replace('<h1>Log a stationary visit</h1>','<a href="/#tools">Back to field tools</a><h1>Log a stationary visit</h1>')
  .replace('In the desktop app, go to Plan, then Check phone GPS scatter.', 'Open the <a href="/#phone">phone checker</a> or use Check phone GPS scatter in the desktop app.'));
await writeFile(join(out,'licenses.txt'),[await read('LICENSE'),'Leaflet',await read('node_modules/leaflet/LICENSE')].join('\n\n'));
const csp = [
  "default-src 'none'", "script-src 'self'", "style-src 'self' 'unsafe-inline'",
  "img-src 'self' blob: data: https://tile.openstreetmap.org", "connect-src 'self'" + (configured?' '+configured:''),
  "frame-ancestors 'none'", "base-uri 'none'", "form-action 'none'", "object-src 'none'"
].join('; ');
const header = (key,value)=>({key,value});
const config = {
  framework:null, buildCommand:'', installCommand:'',
  headers:[
    {source:'/(.*)',headers:[
      header('Content-Security-Policy',csp),
      header('X-Content-Type-Options','nosniff'),
      header('X-Frame-Options','DENY'),
      header('Referrer-Policy','strict-origin-when-cross-origin'),
      header('Permissions-Policy','camera=(), microphone=(), geolocation=(), usb=(), serial=()'),
    ]},
    {source:'/assets/(.*)',headers:[header('Cache-Control','public, max-age=31536000, immutable')]},
    {source:'/logger.html',headers:[
      header('Cache-Control','private, no-store'),
      header('Permissions-Policy','camera=(), microphone=(), geolocation=(self), usb=(), serial=()'),
      header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'none'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
      header('Referrer-Policy','no-referrer'),
    ]},
  ],
};
await writeFile(join(out,'vercel.json'),JSON.stringify(config,null,2)+'\n');
await writeFile(join(out,'robots.txt'),`User-agent: *\nAllow: /\nSitemap: https://${hostname}/sitemap.xml\n`);
await writeFile(join(out,'sitemap.xml'),`<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://${hostname}/</loc></url>
  <url><loc>https://${hostname}/guide.html</loc></url>
</urlset>\n`);
const expectedFiles = new Set(['index.html','logger.html','logger.js','licenses.txt','robots.txt','sitemap.xml','vercel.json',...Object.keys(assets)]);
let hasClient = false;
const manifest = [];
for(const item of await readdir(out,{withFileTypes:true,recursive:true})) {
  if(item.isDirectory() && item.name==='assets')continue;
  const path = join(item.parentPath,item.name);
  const name = path.slice(out.length+1).replaceAll('\\','/');
  if(!item.isFile() || !(expectedFiles.delete(name) || /^assets\/[A-Za-z0-9_-]+\.(js|css)$/.test(name)))
    throw Error('Unexpected public asset '+name);
  const bytes=await readFile(path);
  if(!/\.(jpg|webp|bin)$/.test(name)) {
    const data=bytes.toString();
    if(/ODP_TOKEN|\/api\/processing|session\.js|sb_secret_|sbp_[a-f0-9]{20}|service_role|postgresql:\/\/|[A-Z]:[\\/]Users[\\/]|PRIVATE KEY-----|eyJhbGciOi[A-Za-z0-9_-]+\./i.test(data))
      throw Error('Private or desktop content in '+name);
    if(key && data.includes(key) && data.includes(configured))hasClient=true;
  }
  manifest.push({file:name,size:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
}
if(expectedFiles.size || (!!key !== hasClient)) throw Error('Missing assets or account configuration.');
console.log(`Verified ${manifest.length} public files, ${hasClient?'Supabase accounts':'device-only mode'}.`);
await mkdir(join(site,'build'),{recursive:true});
await writeFile(join(site,'build','manifest.json'),JSON.stringify(manifest,null,2));
