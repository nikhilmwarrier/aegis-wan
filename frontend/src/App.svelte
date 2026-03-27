<script lang="ts">
    import { onMount, onDestroy } from "svelte";
    import { sampleVessels } from "./lib/data";
    import Globe from "./lib/components/Globe.svelte";
    import Logo from "./assets/logo.svg";
    import type { VesselData } from "./lib/helpers/globe";

    let vessels = structuredClone(sampleVessels);
    let intervalId: ReturnType<typeof setInterval>;

    // start only after we get real data
    let started = false;

    async function updateGlobe() {
        try {
            const response = await fetch("http://127.0.0.1:8000/vessels");
            const data = (await response.json()) as VesselData[];
            data.map(console.log);

            vessels = vessels.map((vessel) => {
                const currentVesselData = data.find(
                    (v) => v.name === vessel.name,
                );
                if (!currentVesselData) return vessel;
                return {
                    name: vessel.name,
                    path: vessel.path,
                    pos: currentVesselData.pos,
                };
            });

            if (!started) started = true;
        } catch (err) {
            console.error(err);
        }
    }
    onMount(() => {
        intervalId = setInterval(updateGlobe, 2000);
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
        <Globe vessels={started ? vessels : []} />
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
