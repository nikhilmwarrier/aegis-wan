<script lang="ts">
    import { onMount, onDestroy } from "svelte";
    import createGlobe from "cobe";
    import { smoothRoute } from "../helpers/globe";

    let canvas: HTMLCanvasElement;
    let globe: any;
    let animationId: number;

    interface Vessel {
        name: string;
        route: [number, number][]; // Changed from 'from/to' to an array of waypoints
    }

    // You will need real maritime routing data to make these accurate.
    // These are simplified waypoints routing around landmasses.
    const vessels: Vessel[] = [
        {
            name: "Atlantic Pioneer",
            route: [
                [51.885, 4.2867], // Rotterdam
                [49.5, -5.5], // English Channel exit
                [40.0, -40.0], // Mid-Atlantic
                [40.6677, -74.0407], // New York
            ],
        },
        {
            name: "Pacific Voyager",
            route: [
                [31.35, 121.5], // Shanghai
                [30.0, 130.0], // East China Sea
                [45.0, 160.0], // North Pacific curve
                [33.7292, -118.262], // Los Angeles
            ],
        },
    ];

    const smoothedVessels = vessels.map((v) => ({
        ...v,
        route: smoothRoute(v.route, 4),
    }));

    let phi = 0;
    let baseRotation = 0;
    let targetRotation = 0;
    let velocity = 0;
    let isDragging = false;
    let lastPointerX: number | null = null;
    let globalProgress = 0; // Single progress tracker for simplicity

    // Replaces the complex trig with simple linear interpolation between waypoints
    function getPositionOnRoute(
        route: [number, number][],
        progress: number,
    ): [number, number] {
        if (progress >= 1) return route[route.length - 1];
        if (progress <= 0) return route[0];

        const totalSegments = route.length - 1;
        const exactSegment = progress * totalSegments;
        const segmentIndex = Math.floor(exactSegment);
        const segmentProgress = exactSegment - segmentIndex;

        const start = route[segmentIndex];
        const end = route[segmentIndex + 1];

        // Simple linear interpolation
        const lat = start[0] + (end[0] - start[0]) * segmentProgress;
        let lonDiff = end[1] - start[1];

        // Handle crossing the antimeridian (date line)
        if (lonDiff > 180) lonDiff -= 360;
        if (lonDiff < -180) lonDiff += 360;

        const lon = start[1] + lonDiff * segmentProgress;
        return [lat, lon];
    }

    function getMarkers() {
        return smoothedVessels.map((vessel) => ({
            location: getPositionOnRoute(vessel.route, globalProgress),
            size: 0.04,
            color: [0.94, 0.27, 0.27] as [number, number, number],
        }));
    }

    function getGroundedArcs() {
        const arcs = [];
        for (const vessel of smoothedVessels) {
            for (let i = 0; i < vessel.route.length - 1; i++) {
                arcs.push({
                    from: vessel.route[i],
                    to: vessel.route[i + 1],
                });
            }
        }
        return arcs;
    }

    function onPointerDown(e: PointerEvent) {
        isDragging = true;
        lastPointerX = e.clientX;
        velocity = 0;
    }

    function onPointerMove(e: PointerEvent) {
        if (!isDragging || lastPointerX === null) return;
        const delta = e.clientX - lastPointerX;
        velocity = delta / 200;
        targetRotation += velocity;
        lastPointerX = e.clientX;
    }

    function onPointerUp() {
        isDragging = false;
        lastPointerX = null;
    }

    onMount(() => {
        globe = createGlobe(canvas, {
            devicePixelRatio: 2,
            width: 1200,
            height: 1200,
            phi: 0,
            theta: 0.2,
            dark: 1,
            diffuse: 1.2,
            mapSamples: 16000,
            mapBrightness: 6,
            baseColor: [0.1, 0.1, 0.15],
            markerColor: [0.94, 0.27, 0.27],
            glowColor: [0.3, 0.3, 0.5],
            markers: getMarkers(),
            arcs: getGroundedArcs(), // Use the generated arc segments
            arcColor: [0.2, 0.4, 0.8],
            arcWidth: 1.5,
            arcHeight: 0.005, // NEAR ZERO: Grounds the path to the earth's surface
            markerElevation: 0.02,
        });

        function animate() {
            if (!isDragging) {
                baseRotation += 0.002;
                velocity *= 0.95;
                targetRotation += velocity;
            }

            globalProgress = (globalProgress + 0.002) % 1;

            globe.update({
                phi: baseRotation + targetRotation,
                markers: getMarkers(),
            });

            animationId = requestAnimationFrame(animate);
        }

        animate();
    });

    onDestroy(() => {
        if (globe) globe.destroy();
        if (animationId) cancelAnimationFrame(animationId);
    });
</script>

<div class="globe-container">
    <canvas
        bind:this={canvas}
        on:pointerdown={onPointerDown}
        on:pointermove={onPointerMove}
        on:pointerup={onPointerUp}
        on:pointerleave={onPointerUp}
    ></canvas>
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
        cursor: grab;
    }

    canvas:active {
        cursor: grabbing;
    }
</style>
