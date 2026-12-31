import { defineConfig } from 'vite';

export default defineConfig({
  root:'website',
  publicDir:false, // Only the explicit public file list in tools/assemble.mjs is served.
  define:{
    // Point at a published release even while main contains a new candidate.
    __BETA_VERSION__:JSON.stringify('2.1.0-beta.2'),
  },
  build:{
    outDir:'dist',
    emptyOutDir:true,
    sourcemap:false,
    assetsInlineLimit:8192,
    target:'es2022',
  },
});
