// Node 22.18+ strips type annotations. Only synthetic inputs from visits_parity.py.
import { readFileSync } from 'node:fs';
import { phoneVisit } from '../src/visits.ts';

const cases = JSON.parse(readFileSync(0,'utf8'));
const results = cases.map(settings => {
  try {
    return { visit:phoneVisit(settings) };
  } catch (error) {
    return { error:error.message };
  }
});
process.stdout.write(JSON.stringify(results));
