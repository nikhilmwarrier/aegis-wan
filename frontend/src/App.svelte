<script lang="ts">
    import { onMount, onDestroy } from "svelte";
    import Globe from "./lib/components/Globe.svelte";
    import Logo from "./assets/logo.svg";
    import type { VesselGPSData } from "./lib/helpers/globe";
    import { store } from "./lib/store.svelte";
    import {
        type VesselDevice,
        type DeviceQuery,
        type SimOverview,
    } from "./lib/types";

    const getSafeId = (name: string) =>
        name.replace(/[^a-zA-Z0-9-]/g, "-").toLowerCase();

    let vesselsGPS = $state<VesselGPSData[]>([]);
    let intervalId: ReturnType<typeof setInterval>;

    let vesselDevices = $state<VesselDevice[]>([]);

    async function fetchVesselDevices() {
        try {
            const response = await fetch(
                "http://127.0.0.1:8000/dataservice/device",
            );
            const { data } = (await response.json()) as DeviceQuery;

            vesselDevices = data;
            console.log(data);
        } catch (err) {
            console.error(err);
        }
    }

    async function updateGlobe() {
        try {
            const response = await fetch("http://127.0.0.1:8001/vessels");
            const data = (await response.json()) as VesselGPSData[];

            vesselsGPS = data;
        } catch (err) {
            console.error(err);
        }
    }

    let logs = $state<VesselGPSData[]>([]);
    let logsInterval: ReturnType<typeof setInterval>;

    async function updateLogs() {
        if (!store.selectedVesselId) return;
        if (vesselDevices.length === 0) return;

        const vessel = vesselDevices.find(
            (v) => getSafeId(v.host_name) === store.selectedVesselId,
        );

        if (!vessel) return;

        try {
            const response = await fetch(
                `http://127.0.0.1:8080/logs?system_ip=${vessel.system_ip}`,
            );
            const data = (await response.json()) as VesselGPSData[];

            logs = data;

            console.log(logs);
        } catch (err) {
            console.error(err);
        }
    }

    let simOverview = $state<SimOverview>({});
    let simOverviewInterval: ReturnType<typeof setInterval>;

    async function updateSimOverview() {
        try {
            const response = await fetch("http://127.0.0.1:8000/sim/overview");
            const data = (await response.json()) as SimOverview;

            simOverview = data;

            console.log(simOverview);
        } catch (err) {
            console.error(err);
        }
    }

    onMount(async () => {
        intervalId = setInterval(updateGlobe, 2000);
        simOverviewInterval = setInterval(updateSimOverview, 2000);

        await fetchVesselDevices();
        logsInterval = setInterval(updateLogs, 2000);
    });

    onDestroy(() => {
        if (intervalId) clearInterval(intervalId);
        if (simOverviewInterval) clearInterval(simOverviewInterval);
        if (logsInterval) clearInterval(logsInterval);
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
        <Globe {vesselsGPS} />
    </div>
    <div
        class="h-full flex-1 prose rounded-2xl border p-4 bg-[#181b1f] transition-all"
    >
        {#if store.selectedVesselId}
            {@const name = vesselsGPS.find(
                (v) => v.id === store.selectedVesselId,
            )?.name}
            {#if name}
                <div class="contents" class:invisible={!store.selectedVesselId}>
                    <h2 class="text-primary">
                        {name}
                    </h2>
                    {#each Object.keys(simOverview[name].links) as linkName}
                        {@const link = simOverview[name].links[linkName]}
                        <div>
                            <h3
                                class="text-foreground inline-flex items-center gap-3"
                            >
                                {linkName}
                                <span
                                    class="text-xs px-3 py-1 bg-green-500/10 border-green-500 border rounded-full"
                                    class:hidden={!(
                                        linkName === "5G" &&
                                        simOverview[name].active_color ===
                                            "cellular"
                                    ) &&
                                        !(
                                            linkName === "Satellite" &&
                                            simOverview[name].active_color ===
                                                "biz-internet"
                                        )}
                                >
                                    Active
                                </span>
                            </h3>
                            <p>
                                Health: {link.health}
                                <br />
                                Metrics: {link.live_metrics}
                            </p>
                        </div>
                    {/each}
                </div>
            {/if}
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

    h2,
    h3 {
        margin: 0;
    }

    h2 {
        margin-bottom: 1rem;
    }

    .invisible {
        opacity: 0;
    }
</style>
