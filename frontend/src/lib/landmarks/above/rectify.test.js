import { describe, expect, it } from 'vitest';
import cases from './rectify.cases.json';
import {
  DEFAULT_HFOV_DEG,
  camera,
  cutB,
  focalPx,
  groundQuad,
  heightPerRho,
  hfovOf,
  homography,
  rectify,
  trace,
  unrectify,
} from './rectify.js';

const RAD = Math.PI / 180;

function patternOf(c) {
  return { frame: { width: c.width, height: c.height }, view: c.view, tilt_deg: c.tilt_deg, horizon: c.horizon
    ? { v: c.horizon[0], roll: c.horizon[1] } : null, lens: c.lens ?? null };
}

function close(a, b, tolerance) {
  expect(Math.abs(a - b)).toBeLessThanOrEqual(tolerance * Math.max(1, Math.abs(b)));
}

describe('the engine\'s cases (engine/landmarks/above.py, tests/test_landmarks_above.py)', () => {
  it('holds at least the cases the engine is held to', () => {
    expect(cases.length).toBeGreaterThanOrEqual(5);
  });

  for (const c of cases) {
    it(`lays the frame flat as the engine does: ${c.name}`, () => {
      const cam = camera(patternOf(c));
      close(cam.f, c.f, 1e-12);
      close(cam.tilt / RAD, c.tilt_deg_out, 1e-12);
      close(cam.roll / RAD, c.roll_deg_out, 1e-12);
      close(cutB(cam), c.cut_b, 1e-9);
      close(heightPerRho(cam), c.height_per_rho, 1e-12);
      const h = homography(cam);
      h.forEach((row, i) => row.forEach((value, j) => close(value, c.homography[i][j], 1e-9)));
      c.uv.forEach((uv, i) => {
        const got = rectify(cam, uv);
        if (c.rho[i][0] === null) {
          expect(got).toBeNull();
        } else {
          close(got[0], c.rho[i][0], 1e-6);
          close(got[1], c.rho[i][1], 1e-6);
          // and back
          const back = unrectify(cam, got);
          close(back[0], uv[0], 1e-6);
          close(back[1], uv[1], 1e-6);
        }
      });
      const { quad, uv } = groundQuad(cam);
      uv.forEach((p, i) => {
        close(p[0], c.quad_uv[i][0], 1e-9);
        close(p[1], c.quad_uv[i][1], 1e-9);
      });
      quad.forEach((p, i) => {
        close(p[0], c.quad[i][0], 1e-6);
        close(p[1], c.quad[i][1], 1e-6);
      });
    });
  }
});

describe('the camera', () => {
  it('reads a lens either way, the 35 mm equivalent across the diagonal', () => {
    expect(focalPx({ hfov_deg: 90 }, 4000, 3000)).toBeCloseTo(2000, 9);
    expect(focalPx({ focal35_mm: 43.266615 }, 4000, 3000)).toBeCloseTo(5000, 3);
    expect(focalPx(null, 4000, 3000)).toBeNull();
    expect(hfovOf({ hfov_deg: 66 }, 4000, 3000)).toBe(66);
    expect(hfovOf({ focal35_mm: 24 }, 4000, 3000)).toBeCloseTo(71.5, 0);
  });

  it('assumes a lens when none is said, and says so', () => {
    const cam = camera({ frame: { width: 2000, height: 1500 } });
    expect(cam.lensSaid).toBe(false);
    expect(cam.f).toBeCloseTo(1000 / Math.tan((DEFAULT_HFOV_DEG * RAD) / 2), 9);
  });

  it('refuses what the engine refuses', () => {
    const frame = { width: 4000, height: 3000 };
    expect(() => camera({ frame, view: 'oblique' })).toThrow(/tilt or its horizon/);
    expect(() => camera({ frame, view: 'oblique', tilt_deg: 85 })).toThrow(/tilts more/);
    expect(() => camera({ frame, view: 'oblique', horizon: { v: 0.7, roll: 0 } })).toThrow(/from the ground/);
  });
});

describe('laying a trace flat', () => {
  const pattern = {
    frame: { width: 4000, height: 3000 },
    view: 'oblique',
    horizon: { v: 0.12, roll: 0 },
    lens: { hfov_deg: 70 },
    elements: [
      { id: 'sky', kind: 'road', shape: { kind: 'line', points: [[0.2, 0.05], [0.8, 0.06]] } },
      { id: 'near', kind: 'road', shape: { kind: 'line', points: [[0.2, 0.9], [0.8, 0.7]] } },
      { id: 'cut', kind: 'road', shape: { kind: 'line', points: [[0.5, 0.05], [0.5, 0.9]] } },
      { id: 'house', kind: 'buildings', shape: { kind: 'polygon', points: [[0.4, 0.6], [0.5, 0.6], [0.5, 0.7], [0.4, 0.7]] } },
    ],
  };

  it('drops what lies past the horizon and cuts what crosses it, as the engine does', () => {
    const laid = trace(pattern, camera(pattern));
    expect(laid.dropped).toEqual(['sky']);
    expect(laid.elements.map((e) => e.id)).toEqual(['near', 'cut', 'house']);
    const cut = laid.elements[1].pieces[0];
    expect(cut).toHaveLength(2);
    cut.flat().forEach((v) => expect(Number.isFinite(v)).toBe(true));
  });

  it('keeps a square on the ground square, seen tilted', () => {
    const cam = camera({ frame: { width: 4000, height: 3000 }, view: 'oblique', tilt_deg: 50, lens: { hfov_deg: 70 } });
    const ground = [[-300, -300], [300, -300], [300, 300], [-300, 300]];
    const onFrame = ground.map((p) => unrectify(cam, p));
    expect(Math.abs(onFrame[2][0] - onFrame[3][0])).toBeLessThan(Math.abs(onFrame[1][0] - onFrame[0][0]));
    onFrame.forEach((uv, i) => {
      const back = rectify(cam, uv);
      close(back[0], ground[i][0], 1e-6);
      close(back[1], ground[i][1], 1e-6);
    });
  });

  it('says no ground past the horizon', () => {
    const cam = camera({ frame: { width: 4000, height: 3000 }, view: 'oblique', tilt_deg: 60, lens: { hfov_deg: 70 } });
    expect(unrectify(cam, [0, 1e9])).toBeNull();
    expect(unrectify(cam, [0, -cam.f / Math.sin(cam.tilt) - 1])).toBeNull();
  });
});
