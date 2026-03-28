export interface SimOverview {
  [vesselName: string]: {
    active_color: "cellular" | "satellite";
    active_policy: string;
    links: {
      [color: string]: {
        accumulated_tx_drops: number;
        health: string;
        live_metrics: string;
      };
    };
  };
}
