import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { refreshWeeklyData } from "../api/hooks";
import { putJson } from "../api/client";
import type { Me } from "../api/types";
import { browserTimeZone } from "./browserZone";

/** Keeps the saved time zone equal to the browser's, so weeks follow the person when
 *  they travel. One attempt per zone per page load: if the server refuses a name, this
 *  does not retry in a loop, and the page simply keeps the zone it had. */
export function useTimezoneSync(me: Me) {
  const client = useQueryClient();
  const attempted = useRef<string | null>(null);

  useEffect(() => {
    const zone = browserTimeZone();
    if (!zone || zone === me.timezone || attempted.current === zone) return;
    attempted.current = zone;
    putJson<Me>("/api/me/timezone", { timezone: zone })
      .then((updated) => {
        client.setQueryData(["me"], updated);
        void refreshWeeklyData(client);
      })
      .catch(() => {
        /* a failure only means the zone stays as it was */
      });
  }, [me.timezone, client]);
}
