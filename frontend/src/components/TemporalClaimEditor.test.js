import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';

const editor = readFileSync(new URL('./TemporalClaimEditor.svelte', import.meta.url), 'utf8');
const picker = readFileSync(new URL('./TemporalTargetPicker.svelte', import.meta.url), 'utf8');

describe('temporal Claim editor', () => {
  it('uses the guided time helper and writes the atomic route', () => {
    expect(editor).toContain("import TemporalInput from './TemporalInput.svelte'");
    expect(editor).toContain('<TemporalInput\n    id="temporal-when"');
    expect(editor).toContain('onvaliditychange={(reading) => (whenValid = reading.valid)}');
    expect(editor).toContain('!whenValid || wrongCount || saving || loading');
    expect(editor).toContain("api.post(`/api/cases/${caseId}/timeline/claims`, body)");
    expect(editor).toContain("api.patch(`/api/cases/${caseId}/timeline/claims/${item.owner_id}`, body)");
  });

  it('keeps Claim confidence separate and allows auditable reasoning', () => {
    expect(editor).toContain('<span class="modal-label">Confidence</span>');
    expect(editor).toContain('How this was worked out');
    expect(editor).toContain('As the source put it');
  });

  it('gets about, place and evidence targets from the served relation registry', () => {
    expect(editor).toContain('relationType="about"');
    expect(editor).toContain('relationType="at"');
    expect(editor).toContain('relationType="cites"');
    expect(picker).toContain("relationOptions('claim', entry.type, 'claim')");
    expect(picker).toContain('types={acceptedTypes}');
    expect(picker).toContain("order={relationType === 'cites' ? '-created' : ''}");
  });

  it('keeps the zone a date was stated in, and hands the editor its row', () => {
    expect(editor).toContain("whenZone = chain.entity.attrs?.when_zone ?? item.tz ?? null;");
    expect(editor).toContain('when_zone: (when && whenZone) || null,');
    expect(editor).toContain('zone={whenZone}');
    expect(editor).toContain('onzonechange={(zone) => (whenZone = zone)}');
  });

  it('starts a new claim citing the evidence it was opened from, and an edit from its own', () => {
    expect(editor).toContain('initialCites = [],');
    expect(editor).toContain('cites = initialCites.map(keep);');
    expect(editor).toContain('confidence = item?.confidence ?? initialConfidence;');
  });
});
