"""Landmarks: where a photo was taken, from the things it shows and where they stand from the camera.

The analyst clicks the things a photo shows (a road, a minaret, trees, a field), says roughly how far
each one is, and draws an area on the map. The search ranks the places in that area, with the way the
camera faced from each, by how many of those things the map has where the photo puts them.

- `grid`: the shared vocabulary: the flat raster laid over the area, the clue, the map stack.
- `data`: the map stack for an area, read from OpenFreeMap, Overture and ESA WorldCover.
- `coverage`: how complete the map is there, so a blank map is never read as an empty land.
- `score`: the search itself, and what each place it gives is worth, in words.
- `searches`: a search kept in the case.

It ranks candidates and says why; it never says where the photo was taken (SPEC §8).
"""
