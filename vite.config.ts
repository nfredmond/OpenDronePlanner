import {defineConfig} from 'vite';
export default defineConfig({
  root:'web',
  base:'/',
  build:{
    outDir:'dist',
    emptyOutDir:true,
    rollupOptions:{output:{manualChunks:{leaflet:['leaflet']}}}
  },
  server:{host:'127.0.0.1'}
});
