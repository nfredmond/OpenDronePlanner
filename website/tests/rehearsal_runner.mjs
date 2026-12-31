// Node 22.18+ can erase the module's type-only imports without loading the UI.
import { readFileSync } from 'node:fs';
import { cameras, rehearse } from '../src/rehearsal.ts';

const { cases, image } = JSON.parse(readFileSync(0, 'utf8'));
const results = cases.map(settings => {
  try {
    return { review:rehearse(settings, image) };
  } catch (error) {
    return { error:error.message };
  }
});
process.stdout.write(JSON.stringify({ cameras, results }));
