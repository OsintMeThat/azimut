import { describe, expect, it } from 'vitest';
import * as help from './savePlacesHelp.js';

const said = Object.values(help)
  .filter((one) => typeof one !== 'function')
  .flatMap((one) => (typeof one === 'string' ? [one] : Object.values(one)));
const asked = (link) => new URL(link).searchParams;

describe('how to keep saves on GitHub', () => {
  it('says it is free, and what the token must be allowed', () => {
    expect(help.SAVES_FREE).toMatch(/^Free/);
    expect(help.SAVES_STEPS.join(' ')).toMatch(/Private.*fine-grained token.*Only select repositories.*Contents to Read and write/);
  });

  it('sends two people through a free organisation, never through a wider token', () => {
    expect(help.SAVES_SHARED).toMatch(/free organisation/);
    expect(help.SAVES_SHARED_STEPS.join(' '))
      .toMatch(/New organization.*free plan.*No permission.*private repository.*Invite member.*Write role.*Resource owner.*Pending requests.*Share this case.*Another place/);
    expect(help.SAVES_INVITED_STEPS.join(' ')).toMatch(/invitation.*Resource owner.*Generate token/);
    expect(help.SAVES_DRIVE_STEPS.join(' ')).toMatch(/a folder for the one case.*Share this case.*Another place/);
    expect(said.join(' ')).not.toMatch(/classic/);
  });

  it('keeps each line short and plain', () => {
    for (const line of said) {
      expect(line).not.toMatch(/[—!]|link below/);
      expect(line.length).toBeLessThan(165);
    }
  });

  it('opens the token page with one permission, for the owner the repository names', () => {
    const query = asked(help.savesTokenLink('https://github.com/harbour-desk/azimut-cases'));
    expect(query.get('contents')).toBe('write');
    expect(query.get('target_name')).toBe('harbour-desk');
    expect(query.get('expires_in')).toBe('366');
    expect([...query.keys()].sort()).toEqual(['contents', 'description', 'expires_in', 'name', 'target_name']);
    expect(asked(help.savesTokenLink('')).has('target_name')).toBe(false);
    expect(asked(help.savesTokenLink('a b/c')).has('target_name')).toBe(false);
  });

  it('knows whose a repository is, however it is typed', () => {
    expect(['kestrel/cases', 'https://github.com/kestrel/cases', '@kestrel/cases', 'a b/c', ''].map(help.ownerOf))
      .toEqual(['kestrel', 'kestrel', 'kestrel', '', '']);
  });

  it('opens a new private repository, in the organisation when one is named', () => {
    expect(asked(help.newSavesRepositoryLink()).get('visibility')).toBe('private');
    expect(asked(help.newSavesRepositoryLink()).get('name')).toBe(help.SAVES_REPO);
    expect(asked(help.newSavesRepositoryLink('harbour-desk/')).get('owner')).toBe('harbour-desk');
    expect(asked(help.newSavesRepositoryLink('azimut-cases')).has('owner')).toBe(false);
  });
});
