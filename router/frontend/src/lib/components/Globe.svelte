<script lang="ts">
	import { onMount, onDestroy } from 'svelte';
	import cobe from 'cobe';

	let canvas: HTMLCanvasElement;
	let animationFrame: number | undefined;

	const vessels = [
		{
			name: 'Atlantic Pioneer',
			pos: [51.8850, 4.2867] as [number, number],
			path: generateGreatCircle([51.8850, 4.2867], [40.6677, -74.0407], 40)
		},
		{
			name: 'Pacific Voyager',
			pos: [31.35, 121.5] as [number, number],
			path: generateGreatCircle([31.35, 121.5], [33.7292, -118.2620], 50)
		},
		{
			name: 'Suez Giant',
			pos: [1.2640, 103.8400] as [number, number],
			path: generateGreatCircle([1.2640, 103.8400], [51.8850, 4.2867], 60)
		},
		{
			name: 'Ocean Star',
			pos: [33.7292, -118.2620] as [number, number],
			path: generateGreatCircle([33.7292, -118.2620], [31.35, 121.5], 50)
		}
	];

	function generateGreatCircle(start: [number, number], end: [number, number], points: number): [number, number][] {
		const path: [number, number][] = [];
		const lat1 = start[0] * Math.PI / 180;
		const lon1 = start[1] * Math.PI / 180;
		const lat2 = end[0] * Math.PI / 180;
		const lon2 = end[1] * Math.PI / 180;

		const d = 2 * Math.asin(Math.sqrt(Math.pow(Math.sin((lat2 - lat1) / 2), 2) +
			Math.cos(lat1) * Math.cos(lat2) * Math.pow(Math.sin((lon2 - lon1) / 2), 2)));

		for (let i = 0; i <= points; i++) {
			const f = i / points;
			const A = Math.sin((1 - f) * d) / Math.sin(d);
			const B = Math.sin(f * d) / Math.sin(d);

			const x = A * Math.cos(lat1) * Math.cos(lon1) + B * Math.cos(lat2) * Math.cos(lon2);
			const y = A * Math.cos(lat1) * Math.sin(lon1) + B * Math.cos(lat2) * Math.sin(lon2);
			const z = A * Math.sin(lat1) + B * Math.sin(lat2);

			const lat = Math.atan2(z, Math.sqrt(x * x + y * y)) * 180 / Math.PI;
			const lon = Math.atan2(y, x) * 180 / Math.PI;

			path.push([lat, lon]);
		}

		return path;
	}

	onMount(() => {
		let currentVesselIndex = 0;
		let t = 0;
		const speed = 0.002;

		const kamal = Math.min(window.innerWidth, window.innerHeight) * 0.6;

		/* eslint-disable @typescript-eslint/no-explicit-any */
		(cobe as any)(canvas, {
			devicePixelRatio: 2,
			width: kamal * 2,
			height: kamal * 2,
			phi: 0,
			theta: 0.3,
			dark: 1,
			markers: [] as any[],
			onRender: (state: any) => {
				state.phi += speed * 0.5;

				const markers: any[] = [];

				vessels.forEach((vessel, idx) => {
					const pathPoints = vessel.path;
					const pathIndex = (currentVesselIndex + idx * 0.25) % 1;
					const pointIndex = pathIndex * (pathPoints.length - 1);
					const i = Math.floor(pointIndex);
					const f = pointIndex - i;

					const lat = pathPoints[i][0] * (1 - f) + pathPoints[Math.min(i + 1, pathPoints.length - 1)][0] * f;
					const lon = pathPoints[i][1] * (1 - f) + pathPoints[Math.min(i + 1, pathPoints.length - 1)][1] * f;

					const phi = (lon + 180) * Math.PI / 180;
					const theta = (90 - lat) * Math.PI / 180;

					const r = 1;
					const x = r * Math.sin(theta) * Math.cos(phi);
					const y = r * Math.sin(theta) * Math.sin(phi);
					const z = r * Math.cos(theta);

					markers.push({
						loc: [x, y, z],
						size: 0.05,
						color: '#ef4444'
					});
				});

				state.markers = markers;
				currentVesselIndex = (currentVesselIndex + speed * 0.1) % 1;
			},
			marker: {
				meridian: (lon: number) => `hsl(${180 + lon * 2}, 50%, 50%)`,
				angle: (lat: number) => `hsl(${180 + lat * 2}, 50%, 50%)`,
			}
		});

		animationFrame = 0;
	});

	onDestroy(() => {
		if (animationFrame) cancelAnimationFrame(animationFrame);
	});
</script>

<div class="globe-container">
	<canvas bind:this={canvas}></canvas>
</div>

<style>
	.globe-container {
		width: 100%;
		height: 100%;
		display: flex;
		align-items: center;
		justify-content: center;
	}

	canvas {
		width: 600px;
		height: 600px;
		max-width: 100%;
		max-height: 100%;
	}
</style>
