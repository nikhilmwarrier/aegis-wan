<script lang="ts">
    import Globe from "./lib/components/Globe.svelte";

    const vessels = [
        { pos: [51.8850, 4.2867], path: [] },
        { pos: [31.35, 121.5], path: [] },
        { pos: [1.2640, 103.8400], path: [] },
        { pos: [33.7292, -118.2620], path: [] },
    ];
</script>

<main class="min-h-screen bg-black dark">
    <Globe />
</main>
