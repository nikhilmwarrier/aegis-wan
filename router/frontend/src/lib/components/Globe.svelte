<script lang="ts">
    import { onMount, onDestroy } from "svelte";
    import createGlobe from "cobe";
    import {
        smoothRoute,
        getGroundedArcs,
        type VesselData,
        type VisualVessel,
    } from "../helpers/globe";

    // --- Props ---
    export let vessels: VesselData[] = [];

    // --- State ---
    let canvas: HTMLCanvasElement;
    let globe: any;
    let animationId: number;

    let visualVessels: VisualVessel[] = [];
    let cachedArcs: any[] = [];

    let baseRotation = 0;
    let targetRotation = 0;
    let velocity = 0;
    let isDragging = false;
    let lastPointerX: number | null = null;

    // --- Reactivity ---
    // Listen for prop updates from your server
    $: {
        // Sync targets
        vessels.forEach((vessel, i) => {
            if (!visualVessels[i]) {
                // New vessel: start exactly at the provided position
                visualVessels[i] = {
                    currentPos: [...vessel.pos],
                    targetPos: [...vessel.pos],
                };
            } else {
                // Existing vessel: update target for smooth easing
                visualVessels[i].targetPos = [...vessel.pos];
            }
        });

        // Clean up removed vessels
        if (visualVessels.length > vessels.length) {
            visualVessels.length = vessels.length;
        }

        // Cache the grounded arcs so we don't recalculate heavy routing every frame
        cachedArcs = vessels.flatMap((v) =>
            getGroundedArcs(smoothRoute(v.path, 4)),
        );
    }

    // --- Interaction ---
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

    // --- Lifecycle ---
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
            markers: [],
            arcs: [],
            arcColor: [0.2, 0.4, 0.8],
            arcWidth: 0.75,
            arcHeight: 0.005,
            markerElevation: 0.02,
        });

        function animate() {
            // Handle Globe Drag Momentum
            if (!isDragging) {
                baseRotation += 0.001; // Slower ambient rotation
                velocity *= 0.95;
                targetRotation += velocity;
            }

            // Ease markers towards their server-provided targets
            visualVessels.forEach((v) => {
                // Lattitude easing (Standard)
                v.currentPos[0] += (v.targetPos[0] - v.currentPos[0]) * 0.05;

                // Longitude easing (Accounts for Date Line crossing)
                let lonDiff = v.targetPos[1] - v.currentPos[1];
                if (lonDiff > 180) lonDiff -= 360;
                if (lonDiff < -180) lonDiff += 360;

                v.currentPos[1] += lonDiff * 0.05;

                // Keep longitude clamped between -180 and 180
                v.currentPos[1] =
                    ((((v.currentPos[1] + 180) % 360) + 360) % 360) - 180;
            });

            // Map visual state to COBE markers
            const markers = visualVessels.map((v) => ({
                location: v.currentPos,
                size: 0.04,
                color: [0.94, 0.27, 0.27] as [number, number, number],
            }));

            globe.update({
                phi: baseRotation + targetRotation,
                markers: markers,
                arcs: cachedArcs, // Apply the reactively cached arcs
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
