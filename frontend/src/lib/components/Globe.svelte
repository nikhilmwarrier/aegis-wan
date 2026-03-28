<script lang="ts">
    import { fade } from "svelte/transition";
    import createGlobe from "cobe";
    import {
        smoothRoute,
        getGroundedArcs,
        type VesselData,
        type VisualVessel,
    } from "../helpers/globe";

    // --- Props ---
    let { vessels = [] }: { vessels: VesselData[] } = $props();

    // --- DOM State (Reactive) ---
    // This ONLY updates when the vessels prop changes from the server.
    // It is perfectly safe for Svelte to track this for your HTML template.
    const getSafeId = (name: string) =>
        name.replace(/[^a-zA-Z0-9-]/g, "-").toLowerCase();

    let htmlMarkers = $derived(
        vessels.map((v) => ({
            id: getSafeId(v.name),
            name: v.name,
        })),
    );

    // --- Animation State (Pure JS, NON-Reactive) ---
    // Do NOT use $state here. We mutate this 60fps. Proxies will kill performance.
    let canvas: HTMLCanvasElement;
    let animVessels: (VisualVessel & { id: string })[] = [];
    let cachedArcs: any[] = [];

    let baseRotation = 0;
    let targetRotation = 0;
    let velocity = 0;
    let isDragging = false;
    let lastPointerX: number | null = null;

    // --- Sync Props to Animation State ---
    $effect(() => {
        vessels.forEach((vessel, i) => {
            const safeId = getSafeId(vessel.name);

            if (!animVessels[i]) {
                animVessels[i] = {
                    id: safeId,
                    currentPos: [...vessel.pos],
                    targetPos: [...vessel.pos],
                };
            } else {
                animVessels[i].id = safeId;
                animVessels[i].targetPos = [...vessel.pos];
            }
        });

        if (animVessels.length > vessels.length) {
            animVessels.length = vessels.length;
        }

        // Only recalculate arcs when the vessels actually change
        cachedArcs = vessels.flatMap((v) =>
            getGroundedArcs(smoothRoute(v.path, 4)),
        );
    });

    // --- Interaction ---
    function onPointerDown(e: PointerEvent) {
        isDragging = true;
        lastPointerX = e.clientX;
        velocity = 0;
    }
    function onPointerMove(e: PointerEvent) {
        if (!isDragging || lastPointerX === null) return;
        velocity = (e.clientX - lastPointerX) / 200;
        targetRotation += velocity;
        lastPointerX = e.clientX;
    }
    function onPointerUp() {
        isDragging = false;
        lastPointerX = null;
    }

    // --- Lifecycle ---
    $effect(() => {
        if (!canvas) return;

        const globe = createGlobe(canvas, {
            devicePixelRatio: 2,
            width: 1200,
            height: 1200,
            phi: 0,
            theta: 0.2,
            dark: 1,
            diffuse: 1.2,
            mapSamples: 9600, // If you still get lag, lower this to 4800
            mapBrightness: 6,
            baseColor: [0.1, 0.1, 0.15],
            markerColor: [0.24, 0.27, 0.27],
            glowColor: [0.3, 0.3, 0.5],
            markers: [],
            arcs: [],
            arcColor: [0.2, 0.4, 0.8],
            arcWidth: 0.25,
            arcHeight: 0.005,
            markerElevation: 0.005,
        });

        let animationId: number;

        function animate() {
            if (!isDragging) {
                baseRotation += 0.001;
                velocity *= 0.95;
                targetRotation += velocity;
            }

            animVessels.forEach((v) => {
                v.currentPos[0] += (v.targetPos[0] - v.currentPos[0]) * 0.05;
                let lonDiff = v.targetPos[1] - v.currentPos[1];
                if (lonDiff > 180) lonDiff -= 360;
                if (lonDiff < -180) lonDiff += 360;
                v.currentPos[1] += lonDiff * 0.05;
                v.currentPos[1] =
                    ((((v.currentPos[1] + 180) % 360) + 360) % 360) - 180;
            });

            const markers = animVessels.map((v) => ({
                id: v.id,
                location: v.currentPos,
                size: 0.04,
                color: [0.4, 0.66, 0.37] as [number, number, number],
            }));

            globe.update({
                phi: baseRotation + targetRotation,
                markers: markers,
                arcs: cachedArcs,
            });

            animationId = requestAnimationFrame(animate);
        }

        animate();

        return () => {
            globe.destroy();
            cancelAnimationFrame(animationId);
        };
    });
</script>

<div class="globe-wrapper" in:fade={{ duration: 1000 }}>
    <canvas
        bind:this={canvas}
        onpointerdown={onPointerDown}
        onpointermove={onPointerMove}
        onpointerup={onPointerUp}
        onpointerleave={onPointerUp}
    ></canvas>

    {#each htmlMarkers as m}
        <div
            class="marker-label"
            style="position-anchor: --cobe-{m.id}; opacity: var(--cobe-visible-{m.id}, 0);"
        >
            {m.name}
        </div>
    {/each}
</div>

<style>
    .globe-wrapper {
        position: relative;
        width: 600px;
        height: 600px;
        max-width: 100%;
        max-height: 100%;
    }

    canvas {
        width: 100%;
        height: 100%;
        cursor: grab;
        display: block;
    }

    canvas:active {
        cursor: grabbing;
    }

    .marker-label {
        position: absolute;
        bottom: anchor(top);
        left: anchor(center);
        translate: -50% 0;
        margin-bottom: 8px;
        padding: 0.25rem 0.5rem;
        background: #1a1a1a;
        color: #fff;
        font-size: 0.75rem;
        border-radius: 4px;
        white-space: nowrap;
        pointer-events: none;
        transition: opacity 0.3s;
    }
</style>
