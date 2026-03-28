<script lang="ts">
    import { onMount, onDestroy } from "svelte";
    import Globe from "./lib/components/Globe.svelte";
    import Logo from "./assets/logo.svg";
    import type { VesselData } from "./lib/helpers/globe";
    import { store } from "./lib/store.svelte";

    let vessels: VesselData[] = [];
    let intervalId: ReturnType<typeof setInterval>;

    async function updateGlobe() {
        try {
            const response = await fetch("http://127.0.0.1:8001/vessels");
            const data = (await response.json()) as VesselData[];

            vessels = data;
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
    <div class="margin-auto w-fit flex-1 flex items-center justify-center">
        <Globe {vessels} />
    </div>
    <div
        class="h-full flex-1 prose rounded-2xl border p-4 bg-[#181b1f] transition-all"
    >
        {#if store.selectedVesselId}
            <div class="contents" class:invisible={!store.selectedVesselId}>
                <h2 class="text-primary">
                    {vessels.find((v) => v.id === store.selectedVesselId)?.name}
                </h2>
                <ul class="text-primary">
                    <li>Status 1</li>
                    <li>Status 2</li>
                    <li>Status 3</li>
                </ul>
            </div>
        {/if}
        <!-- <iframe
            src="http://localhost:3000/d-solo/adzt4q6/router?orgId=1&from=1774691261980&to=1774691561980&timezone=browser&refresh=5s&panelId=panel-2&__feature.dashboardScene=true"
            width="500"
            height="400"
            frameborder="0"
            title="Jitter"
        ></iframe> -->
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

    .invisible {
        opacity: 0;
    }
</style>
