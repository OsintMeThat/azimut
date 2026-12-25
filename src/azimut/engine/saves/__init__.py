"""A case saved online: sealed on this computer, then kept in a place the analyst chose.

The place is a folder (one a drive's own app sends on, a disk, a NAS) or the releases of a
private GitHub repository. Azimut signs in to no drive and runs no server: it writes sealed
files there when the analyst presses, and reads them back when they press.

- `format`    what a save is on disk: its record (`.azs`) and its packs (`.azp`), both sealed;
- `stores`    where those files go: the `Store` every place answers to, and the folder one;
- `github`    the same `Store` over a private repository's releases;
- `places`    which places this computer has, and the one the analyst chose;
- `keys`      the case keys this computer holds, so a password is typed once;
- `link`      which saves a case on this computer follows, and what the last one held;
- `scan`      the files of a case that travel, and their hashes;
- `changes`   what differs between two states of a case, as things rather than files;
- `history`   which save came from which, and what somebody else saved since;
- `saving`    makes one save;
- `bringing`  reads the saves of a place and brings one back as a case;
- `joining`   puts somebody else's save together with the case here;
- `comparing` the three states of a joining, thing by thing, and what is left to ask (`sides` holds
  a state, `threeway` meets two values, `records` two JSON files, `carrying` follows a new name,
  `asking` words a question);
- `applying`  writes a joining into the live case, whole or not at all;
- `runs`      the work in progress, one at a time per case.

**What never travels**: the Trash, a plugin's own folder (Scout's), the exports and the caches
(`scan.NOT_SAVED`), and nothing outside the case folder does, so no setting and no key.

**Nothing is ever rewritten in a place.** A save only adds files, each under a name of its own,
so two computers saving at once leave two saves and neither loses its own.
"""
