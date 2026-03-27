<script lang="ts">
    import { onMount, onDestroy } from "svelte";
    import { sampleVessels } from "./lib/data";
    import Globe from "./lib/components/Globe.svelte";

    let vessels = structuredClone(sampleVessels);
    let intervalId: ReturnType<typeof setInterval>;

    // Helper to find the closest segment on the path to move along
    function nudgePosition(vessel: any) {
        // This is a rough mock: it just moves the lat/lon slightly towards the end of the route
        // In a real app, your server provides exact live GPS coordinates.
        const endPoint = vessel.path[vessel.path.length - 1];

        const latDiff = endPoint[0] - vessel.pos[0];
        const lonDiff = endPoint[1] - vessel.pos[1];

        // Move 0.5% closer to the destination every tick
        vessel.pos[0] += latDiff * 0.005;
        vessel.pos[1] += lonDiff * 0.005;

        return vessel;
    }

    onMount(() => {
        // Simulate a server update every 2 seconds
        intervalId = setInterval(() => {
            vessels = vessels.map(nudgePosition);
        }, 2000);
    });

    onDestroy(() => {
        if (intervalId) clearInterval(intervalId);
    });
</script>

<Globe {vessels} />
