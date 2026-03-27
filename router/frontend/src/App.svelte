<script lang="ts">
    import Globe from "./lib/components/Globe.svelte";

    const vessels = [
        { pos: [51.885, 4.2867], path: [] },
        { pos: [31.35, 121.5], path: [] },
        { pos: [1.264, 103.84], path: [] },
        { pos: [33.7292, -118.262], path: [] },
    ];
</script>

<main class="min-h-screen">
    <Globe />
</main>
