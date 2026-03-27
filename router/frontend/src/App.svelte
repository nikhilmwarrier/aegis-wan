<script lang="ts">
    import { onMount, onDestroy } from "svelte";
    import { sampleVessels } from "./lib/data";
    import Globe from "./lib/components/Globe.svelte";
    import Logo from "./assets/logo.svg";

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

<nav class="w-full border-b">
    <div class="max-w-7xl mx-auto py-5 flex items-center gap-2">
        <img alt="Aegis Logo" class="h-18" src={Logo} />
        <h1 class="font-serif text-6xl translate-y-1.5">Aegis</h1>
    </div>
</nav>
<section
    class="max-w-7xl mx-auto flex items-center justify-center gap-6 p-4 w-full"
>
    <div class="margin-auto w-fit flex-1">
        <Globe {vessels} />
    </div>
    <div class="h-full flex-1 prose rounded-2xl border p-4 bg-[#181b1f]">
        <h2 class="text-primary">Current Statistics</h2>
        <ul class="text-primary">
            <li>Status 1</li>
            <li>Status 2</li>
            <li>Status 3</li>
        </ul>

        <iframe
            src="https://play.grafana.org/d-solo/000000109/the-four-golden-signals?orgId=1&from=1774621694634&to=1774643294634&timezone=browser&panelId=panel-1&__feature.dashboardScene=true"
            width="500"
            height="400"
            frameborder="0"
            title="grafana"
        ></iframe>
    </div>
</section>

<style>
    h1 {
        background: linear-gradient(
            to bottom,
            #cccccc 22%,
            #b8b8b8 26%,
            #b8b8b8 27%,
            #d9d9d9 40%,
            #777 78%
        );
        line-height: 1.25;
        background-position: 0 0;
        background-clip: text;
        -webkit-text-fill-color: transparent;
        color: #fff;
    }
</style>
