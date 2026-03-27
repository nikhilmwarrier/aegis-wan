// Helper to keep longitude between -180 and 180
export function wrapLon(lon: number): number {
  return ((((lon + 180) % 360) + 360) % 360) - 180;
}

// Chaikin's algorithm: Snips sharp corners to create smooth curves
export function smoothRoute(
  route: [number, number][],
  iterations = 4,
): [number, number][] {
  let currentPath = [...route];

  for (let iter = 0; iter < iterations; iter++) {
    const newPath: [number, number][] = [];
    newPath.push(currentPath[0]); // Anchor the start point

    for (let i = 0; i < currentPath.length - 1; i++) {
      const p0 = currentPath[i];
      const p1 = currentPath[i + 1];

      const lat0 = p0[0],
        lon0 = p0[1];
      let lat1 = p1[0],
        lon1 = p1[1];

      // Prevent path from snapping backwards across the globe
      if (lon1 - lon0 > 180) lon1 -= 360;
      if (lon1 - lon0 < -180) lon1 += 360;

      // Generate points at 25% and 75% along the segment
      const q0Lat = lat0 * 0.75 + lat1 * 0.25;
      const q0Lon = wrapLon(lon0 * 0.75 + lon1 * 0.25);

      const q1Lat = lat0 * 0.25 + lat1 * 0.75;
      const q1Lon = wrapLon(lon0 * 0.25 + lon1 * 0.75);

      newPath.push([q0Lat, q0Lon]);
      newPath.push([q1Lat, q1Lon]);
    }
    newPath.push(currentPath[currentPath.length - 1]); // Anchor the end point
    currentPath = newPath;
  }
  return currentPath;
}
