import { useCallback, useEffect, useState } from "react";
import type { DashboardData } from "../data/dashboardData";
import { dashboardData as fallbackData } from "../data/dashboardData";

export function useDashboard(isoWeek?: string) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  const refetch = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    setLoading(true);
    const params = isoWeek ? `?iso_week=${encodeURIComponent(isoWeek)}` : "";
    fetch(`/api/dashboard${params}`)
      .then((res) => {
        if (!res.ok) throw new Error(`API ${res.status}`);
        return res.json();
      })
      .then((json: DashboardData) => {
        setData(json);
        setError(null);
      })
      .catch((err: Error) => {
        setError(err.message);
        setData(fallbackData);
      })
      .finally(() => setLoading(false));
  }, [isoWeek, tick]);

  return { data: data ?? fallbackData, loading, error, refetch };
}
