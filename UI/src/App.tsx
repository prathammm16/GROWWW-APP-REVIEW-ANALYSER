import {
  Activity,
  BarChart3,
  Bell,
  ChevronRight,
  FileText,
  LayoutDashboard,
  Loader2,
  Mail,
  MessageSquare,
  Search,
  Send,
  Settings,
  Sparkles,
  Tag,
  Truck,
  User,
} from "lucide-react";
import { useCallback, useState } from "react";
import { formatGenerateMessage, generatePulse, openGoogleDoc } from "./api/pulseApi";
import type { DashboardData } from "./data/dashboardData";
import { useDashboard } from "./hooks/useDashboard";

export type NavView =
  | "Overview"
  | "Weekly Pulse"
  | "Review Intelligence"
  | "Themes & Insights"
  | "Deliveries"
  | "Audit Trail";

const navItems: { icon: typeof LayoutDashboard; label: NavView }[] = [
  { icon: LayoutDashboard, label: "Overview" },
  { icon: Activity, label: "Weekly Pulse" },
  { icon: MessageSquare, label: "Review Intelligence" },
  { icon: Tag, label: "Themes & Insights" },
  { icon: Truck, label: "Deliveries" },
  { icon: FileText, label: "Audit Trail" },
];

function Stars({ rating }: { rating: number }) {
  return (
    <div className="flex gap-0.5">
      {[1, 2, 3, 4, 5].map((n) => (
        <span
          key={n}
          className={n <= rating ? "text-pulse-accent" : "text-pulse-border"}
        >
          ★
        </span>
      ))}
    </div>
  );
}

function DonutChart({ value }: { value: number }) {
  const deg = (value / 100) * 360;
  return (
    <div className="relative flex h-36 w-36 items-center justify-center">
      <div
        className="absolute inset-0 rounded-full"
        style={{
          background: `conic-gradient(#00e5b0 ${deg}deg, #24332d ${deg}deg)`,
        }}
      />
      <div className="absolute inset-3 flex flex-col items-center justify-center rounded-full bg-pulse-card">
        <span className="text-3xl font-bold text-pulse-accent">{value}%</span>
        <span className="text-xs text-pulse-muted">Healthy</span>
      </div>
    </div>
  );
}

function BarChart({
  current,
  last,
  labels,
}: {
  current: number[];
  last: number[];
  labels: string[];
}) {
  const max = Math.max(...current, ...last, 1);
  return (
    <div className="flex h-40 items-end justify-between gap-2 px-1">
      {labels.map((label, i) => (
        <div key={label} className="flex flex-1 flex-col items-center gap-2">
          <div className="flex h-32 w-full items-end justify-center gap-1">
            <div
              className="w-3 rounded-t bg-pulse-border"
              style={{ height: `${(last[i] / max) * 100}%` }}
            />
            <div
              className="w-3 rounded-t bg-pulse-accent"
              style={{ height: `${(current[i] / max) * 100}%` }}
            />
          </div>
          <span className="text-[10px] text-pulse-muted">{label}</span>
        </div>
      ))}
    </div>
  );
}

function Sidebar({
  active,
  onNavigate,
}: {
  active: NavView;
  onNavigate: (view: NavView) => void;
}) {
  return (
    <aside className="sticky top-0 flex h-screen w-56 shrink-0 flex-col border-r border-pulse-border bg-pulse-panel">
      <div className="shrink-0 border-b border-pulse-border px-5 py-5">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-pulse-accent/15">
            <Sparkles className="h-4 w-4 text-pulse-accent" />
          </div>
          <div>
            <p className="text-sm font-semibold text-white">Groww Pulse</p>
            <p className="text-[10px] uppercase tracking-widest text-pulse-muted">
              Internal AI Platform
            </p>
          </div>
        </div>
      </div>

      <nav className="min-h-0 flex-1 space-y-1 overflow-y-auto px-3 py-4">
        {navItems.map(({ icon: Icon, label }) => (
          <button
            key={label}
            type="button"
            onClick={() => onNavigate(label)}
            className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition ${
              active === label
                ? "border border-pulse-accent/30 bg-pulse-accent/10 text-pulse-accent"
                : "text-pulse-muted hover:bg-pulse-card hover:text-pulse-text"
            }`}
          >
            <Icon className="h-4 w-4 shrink-0" />
            {label}
          </button>
        ))}
      </nav>

      <div className="mt-auto shrink-0 space-y-1 border-t border-pulse-border bg-pulse-panel px-3 py-4">
        <button
          type="button"
          className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm text-pulse-muted hover:bg-pulse-card hover:text-pulse-text"
        >
          <Settings className="h-4 w-4" />
          Settings
        </button>
        <div className="mt-2 flex items-center gap-3 rounded-lg px-3 py-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-pulse-accent/20">
            <User className="h-4 w-4 text-pulse-accent" />
          </div>
          <div>
            <p className="text-xs font-medium text-white">User Profile</p>
            <p className="text-[10px] text-pulse-muted">Admin Access</p>
          </div>
        </div>
      </div>
    </aside>
  );
}

function Header({
  data,
  onGenerate,
  onOpenDoc,
  generating,
  openingDoc,
}: {
  data: DashboardData;
  onGenerate: () => void;
  onOpenDoc: () => void;
  generating: boolean;
  openingDoc: boolean;
}) {
  return (
    <header className="sticky top-0 z-20 flex shrink-0 items-center justify-between border-b border-pulse-border bg-pulse-panel px-6 py-4 backdrop-blur">
      <div>
        <h1 className="text-xl font-semibold text-white">
          Customer Voice Intelligence
        </h1>
        <p className="text-xs text-pulse-muted">
          Groww Google Play · {data.sectionHeading}
        </p>
      </div>

      <div className="flex flex-1 items-center justify-center px-8">
        <div className="relative w-full max-w-md">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-pulse-muted" />
          <input
            type="search"
            placeholder="Search insights..."
            className="w-full rounded-lg border border-pulse-border bg-pulse-card py-2 pl-10 pr-4 text-sm text-pulse-text placeholder:text-pulse-muted focus:border-pulse-accent/50 focus:outline-none focus:ring-1 focus:ring-pulse-accent/30"
          />
        </div>
      </div>

      <div className="flex items-center gap-3">
        <button
          type="button"
          disabled={generating || openingDoc}
          onClick={onGenerate}
          className="flex items-center gap-2 rounded-lg bg-pulse-accent px-4 py-2 text-sm font-semibold text-pulse-bg hover:bg-pulse-accentDim disabled:cursor-not-allowed disabled:opacity-60"
        >
          {generating ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Send className="h-4 w-4" />
          )}
          {generating ? "Generating…" : "Generate"}
        </button>
        <button
          type="button"
          disabled={generating || openingDoc}
          onClick={onOpenDoc}
          className="flex items-center gap-2 rounded-lg border border-pulse-border px-4 py-2 text-sm text-pulse-text hover:bg-pulse-card disabled:cursor-not-allowed disabled:opacity-60"
        >
          {openingDoc && <Loader2 className="h-4 w-4 animate-spin" />}
          Go to Report
        </button>
        <button
          type="button"
          className="rounded-lg p-2 text-pulse-muted hover:bg-pulse-card hover:text-pulse-text"
        >
          <FileText className="h-5 w-5" />
        </button>
        <button
          type="button"
          className="relative rounded-lg p-2 text-pulse-muted hover:bg-pulse-card hover:text-pulse-text"
        >
          <Bell className="h-5 w-5" />
          <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-pulse-red" />
        </button>
      </div>
    </header>
  );
}

function StatCards({ data }: { data: DashboardData }) {
  const { stats } = data;
  const cards = [
    {
      label: "Total Reviews",
      value: stats.totalReviews.toLocaleString(),
      delta: stats.totalReviewsDelta,
      deltaPositive: true,
      icon: MessageSquare,
    },
    {
      label: "Avg Rating",
      value: stats.avgRating.toFixed(1),
      stars: true,
      icon: BarChart3,
    },
    {
      label: "Emerging Themes",
      value: String(stats.emergingThemes),
      delta: stats.emergingThemesDelta,
      deltaPositive: true,
      icon: Tag,
    },
    {
      label: "Critical Issues",
      value: String(stats.criticalIssues),
      delta: stats.criticalIssuesDelta,
      deltaPositive: false,
      icon: Activity,
      alert: true,
    },
    {
      label: "Reports Delivered",
      value: String(stats.reportsDelivered),
      check: true,
      icon: FileText,
    },
    {
      label: "Sentiment",
      value: `${stats.sentiment}%`,
      bar: stats.sentiment,
      icon: Sparkles,
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      {cards.map((card) => (
        <div key={card.label} className="card p-4">
          <div className="mb-3 flex items-start justify-between">
            <span className="stat-label">{card.label}</span>
            <card.icon className="h-4 w-4 text-pulse-muted" />
          </div>
          <p className="text-2xl font-bold text-white">{card.value}</p>
          {card.delta && (
            <p
              className={`mt-1 text-xs font-medium ${
                card.deltaPositive ? "text-pulse-accent" : "text-pulse-red"
              }`}
            >
              {card.delta}
            </p>
          )}
          {card.stars && (
            <div className="mt-2">
              <Stars rating={Math.round(stats.avgRating)} />
            </div>
          )}
          {card.check && (
            <p className="mt-1 text-xs text-pulse-accent">✓ Delivered</p>
          )}
          {card.bar !== undefined && (
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-pulse-border">
              <div
                className="h-full rounded-full bg-pulse-accent"
                style={{ width: `${card.bar}%` }}
              />
            </div>
          )}
          {card.alert && (
            <p className="mt-1 text-[10px] text-pulse-red">Needs attention</p>
          )}
        </div>
      ))}
    </div>
  );
}

function ChartsRow({ data }: { data: DashboardData }) {
  const { stats, weeklyTrend, platformSplit } = data;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className="card flex flex-col items-center p-5">
        <h3 className="mb-4 w-full text-sm font-semibold text-white">
          Overall Sentiment Score
        </h3>
        <DonutChart value={stats.sentiment} />
      </div>

      <div className="card p-5">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">
            Weekly Sentiment Trend
          </h3>
          <div className="flex gap-3 text-[10px] text-pulse-muted">
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm bg-pulse-accent" />
              Current Week
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-sm bg-pulse-border" />
              Last Week
            </span>
          </div>
        </div>
        <BarChart
          current={weeklyTrend.current}
          last={weeklyTrend.last}
          labels={weeklyTrend.labels}
        />
      </div>

      <div className="card p-5">
        <h3 className="mb-4 text-sm font-semibold text-white">Platform Split</h3>
        <div className="space-y-4">
          <div>
            <div className="mb-1 flex justify-between text-xs">
              <span className="text-pulse-muted">Google Play</span>
              <span className="font-medium text-pulse-accent">
                {platformSplit.googlePlay}%
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-pulse-border">
              <div
                className="h-full rounded-full bg-pulse-accent"
                style={{ width: `${platformSplit.googlePlay}%` }}
              />
            </div>
          </div>
          <div>
            <div className="mb-1 flex justify-between text-xs">
              <span className="text-pulse-muted">App Store</span>
              <span className="font-medium text-pulse-muted">
                {platformSplit.appStore}%
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-pulse-border">
              <div
                className="h-full rounded-full bg-pulse-border"
                style={{ width: `${platformSplit.appStore || 2}%` }}
              />
            </div>
          </div>
          <p className="text-[10px] text-pulse-muted">
            Groww scope: Google Play only
          </p>
        </div>
      </div>
    </div>
  );
}

function ThemeCards({ data }: { data: DashboardData }) {
  const tagColors = {
    TRENDING: "bg-pulse-red/15 text-pulse-red",
    STEADY: "bg-pulse-amber/15 text-pulse-amber",
    POSITIVE: "bg-pulse-accent/15 text-pulse-accent",
  };

  return (
    <section>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-white">Top Customer Themes</h2>
        <button
          type="button"
          className="flex items-center gap-1 text-xs text-pulse-accent hover:underline"
        >
          View all <ChevronRight className="h-3 w-3" />
        </button>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {data.themes.map((theme) => (
          <div
            key={theme.title}
            className="card flex flex-col p-4 transition hover:border-pulse-accent/30 hover:shadow-glow"
          >
            <div className="mb-3 flex items-center justify-between">
              <span className={`badge ${tagColors[theme.tag]}`}>{theme.tag}</span>
              <span
                className={`text-xs font-semibold ${
                  theme.severity === "critical"
                    ? "text-pulse-red"
                    : theme.severity === "positive"
                      ? "text-pulse-accent"
                      : "text-pulse-amber"
                }`}
              >
                {theme.change}
              </span>
            </div>
            <h3 className="mb-2 font-semibold text-white">{theme.title}</h3>
            <p className="mb-3 flex-1 text-xs leading-relaxed text-pulse-muted">
              {theme.summary}
            </p>
            <blockquote className="mb-3 border-l-2 border-pulse-accent/40 pl-3 text-xs italic text-pulse-text/80">
              &ldquo;{theme.quote}&rdquo;
            </blockquote>
            <div
              className={`rounded-lg p-2.5 text-[11px] ${
                theme.severity === "critical"
                  ? "bg-pulse-red/10 text-pulse-red"
                  : theme.severity === "positive"
                    ? "bg-pulse-accent/10 text-pulse-accent"
                    : "bg-pulse-amber/10 text-pulse-amber"
              }`}
            >
              <span className="font-semibold">Recommended Action: </span>
              {theme.action}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function FeedAndRecommendations({ data }: { data: DashboardData }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="card p-4">
        <h3 className="mb-4 text-sm font-semibold text-white">Verified Feed</h3>
        <div className="space-y-4">
          {data.feed.map((item) => (
            <div
              key={item.name + item.time}
              className="border-b border-pulse-border pb-4 last:border-0 last:pb-0"
            >
              <div className="mb-2 flex items-start gap-3">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-pulse-accent/15 text-xs font-semibold text-pulse-accent">
                  {item.initials}
                </div>
                <div className="flex-1">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium text-white">
                      {item.name}
                    </span>
                    <span className="text-[10px] text-pulse-muted">
                      {item.time}
                    </span>
                  </div>
                  <Stars rating={item.rating} />
                </div>
              </div>
              <p className="mb-2 pl-11 text-xs leading-relaxed text-pulse-muted">
                {item.text}
              </p>
              <div className="flex flex-wrap gap-1 pl-11">
                {item.tags.map((tag) => (
                  <span
                    key={tag}
                    className="badge bg-pulse-border/50 text-pulse-muted"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card p-4">
        <h3 className="mb-4 text-sm font-semibold text-white">
          AI Recommendations
        </h3>
        <div className="space-y-3">
          {data.recommendations.map((rec) => (
            <div
              key={rec.title}
              className="flex gap-3 rounded-lg border border-pulse-border bg-pulse-panel/50 p-3"
            >
              <div
                className={`w-1 shrink-0 rounded-full ${
                  rec.severity === "critical" ? "bg-pulse-red" : "bg-pulse-accent"
                }`}
              />
              <div>
                <p className="text-sm font-medium text-white">{rec.title}</p>
                <div className="mt-1 flex gap-2">
                  <span
                    className={`badge ${
                      rec.impact === "High Impact"
                        ? "bg-pulse-red/15 text-pulse-red"
                        : "bg-pulse-accent/15 text-pulse-accent"
                    }`}
                  >
                    {rec.impact}
                  </span>
                  <span className="badge bg-pulse-border/50 text-pulse-muted">
                    {rec.effort}
                  </span>
                </div>
                <p className="mt-2 text-xs text-pulse-muted">{rec.description}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function DeliveryAndAudit({ data }: { data: DashboardData }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="card p-4">
        <h3 className="mb-4 text-sm font-semibold text-white">
          Delivery Center
        </h3>
        <div className="space-y-3">
          {data.deliveries.map((d) => (
            <div
              key={d.title}
              className="flex items-center justify-between rounded-lg border border-pulse-border bg-pulse-panel/50 p-3"
            >
              <div className="flex items-center gap-3">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-pulse-accent/10">
                  {d.title.includes("Gmail") ? (
                    <Mail className="h-4 w-4 text-pulse-accent" />
                  ) : (
                    <FileText className="h-4 w-4 text-pulse-accent" />
                  )}
                </div>
                <div>
                  <p className="text-sm font-medium text-white">{d.title}</p>
                  <p className="text-[10px] text-pulse-muted">{d.subtitle}</p>
                </div>
              </div>
              <div className="text-right">
                <span className="badge bg-pulse-accent/15 text-pulse-accent">
                  {d.status.toUpperCase()}
                </span>
                <p className="mt-1 text-[10px] text-pulse-muted">{d.time}</p>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card p-4">
        <h3 className="mb-4 text-sm font-semibold text-white">Audit Trail</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-pulse-border text-pulse-muted">
                <th className="pb-2 font-medium">RUN ID</th>
                <th className="pb-2 font-medium">SOURCE</th>
                <th className="pb-2 font-medium">TOKENS</th>
                <th className="pb-2 font-medium">STATUS</th>
              </tr>
            </thead>
            <tbody>
              {data.audit.map((row) => (
                <tr
                  key={row.runId}
                  className="border-b border-pulse-border/50 last:border-0"
                >
                  <td className="py-2.5 font-mono text-[10px] text-pulse-text">
                    {row.runId}
                  </td>
                  <td className="py-2.5 text-pulse-muted">{row.source}</td>
                  <td className="py-2.5 text-pulse-muted">{row.tokens}</td>
                  <td className="py-2.5">
                    <span
                      className={`badge ${
                        row.status === "SUCCESS"
                          ? "bg-pulse-accent/15 text-pulse-accent"
                          : "bg-pulse-amber/15 text-pulse-amber"
                      }`}
                    >
                      {row.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function ReportPreview({ data }: { data: DashboardData }) {
  const { reportPreview } = data;
  return (
    <section className="card overflow-hidden">
      <div className="border-b border-pulse-border bg-pulse-panel/50 px-5 py-3">
        <p className="text-[10px] uppercase tracking-widest text-pulse-muted">
          Report Preview
        </p>
      </div>
      <div className="p-6">
        <h2 className="text-lg font-bold text-white">{reportPreview.title}</h2>
        <p className="text-xs text-pulse-muted">{reportPreview.subtitle}</p>

        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-pulse-border bg-pulse-panel/50 p-4">
            <p className="stat-label mb-1">Sentiment Volume</p>
            <p className="text-lg font-semibold text-pulse-accent">
              {reportPreview.sentimentVolume}
            </p>
          </div>
          <div className="rounded-lg border border-pulse-border bg-pulse-panel/50 p-4">
            <p className="stat-label mb-1">Analysis Coverage</p>
            <p className="text-lg font-semibold text-white">
              {reportPreview.resolutionSpeed}
            </p>
          </div>
        </div>

        <div className="mt-5">
          <h4 className="mb-2 text-sm font-semibold text-white">
            Strategic Overview
          </h4>
          <p className="text-sm leading-relaxed text-pulse-muted">
            {reportPreview.overview}
          </p>
        </div>

        <div className="mt-5 rounded-lg border border-dashed border-pulse-border bg-pulse-panel/30 p-8 text-center">
          <BarChart3 className="mx-auto mb-2 h-8 w-8 text-pulse-muted" />
          <p className="text-xs text-pulse-muted">
            Sentiment Comparison vs competitors
          </p>
        </div>

        <div className="mt-4 flex justify-between text-[10px] text-pulse-muted">
          <span>Generated by Groww AI</span>
          <span>Internal Only · {data.isoWeek}</span>
        </div>
      </div>
    </section>
  );
}

export default function App() {
  const { data, loading, error, refetch } = useDashboard();
  const [activeNav, setActiveNav] = useState<NavView>("Overview");
  const [generating, setGenerating] = useState(false);
  const [openingDoc, setOpeningDoc] = useState(false);
  const [toast, setToast] = useState<{ type: "ok" | "err"; msg: string } | null>(
    null,
  );

  const showToast = useCallback((type: "ok" | "err", msg: string) => {
    setToast({ type, msg });
    setTimeout(() => setToast(null), 6000);
  }, []);

  const handleGenerate = useCallback(async () => {
    setGenerating(true);
    try {
      const result = await generatePulse(data.isoWeek);
      refetch();
      const { type, message } = formatGenerateMessage(result);
      showToast(type, message);
    } catch (err) {
      showToast(
        "err",
        err instanceof Error ? err.message : "Generate failed",
      );
    } finally {
      setGenerating(false);
    }
  }, [data.isoWeek, refetch, showToast]);

  const handleOpenDoc = useCallback(async () => {
    setOpeningDoc(true);
    try {
      await openGoogleDoc(data.isoWeek);
      showToast("ok", `Report opened for ${data.isoWeek}.`);
    } catch (err) {
      showToast(
        "err",
        err instanceof Error ? err.message : "Could not open report",
      );
    } finally {
      setOpeningDoc(false);
    }
  }, [data.isoWeek, showToast]);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-pulse-bg">
        <div className="flex flex-col items-center gap-3 text-pulse-muted">
          <Loader2 className="h-8 w-8 animate-spin text-pulse-accent" />
          <p className="text-sm">Loading Groww Pulse…</p>
        </div>
      </div>
    );
  }

  const renderMain = () => {
    switch (activeNav) {
      case "Weekly Pulse":
        return (
          <>
            <StatCards data={data} />
            <ReportPreview data={data} />
          </>
        );
      case "Review Intelligence":
        return <FeedAndRecommendations data={data} />;
      case "Themes & Insights":
        return (
          <>
            <ThemeCards data={data} />
            <ChartsRow data={data} />
          </>
        );
      case "Deliveries":
        return <DeliveryAndAudit data={data} />;
      case "Audit Trail":
        return (
          <div className="card p-4">
            <h3 className="mb-4 text-sm font-semibold text-white">Audit Trail</h3>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-pulse-border text-pulse-muted">
                  <th className="pb-2 font-medium">RUN ID</th>
                  <th className="pb-2 font-medium">SOURCE</th>
                  <th className="pb-2 font-medium">TOKENS</th>
                  <th className="pb-2 font-medium">STATUS</th>
                </tr>
              </thead>
              <tbody>
                {data.audit.map((row) => (
                  <tr
                    key={row.runId}
                    className="border-b border-pulse-border/50 last:border-0"
                  >
                    <td className="py-2.5 font-mono text-[10px]">{row.runId}</td>
                    <td className="py-2.5 text-pulse-muted">{row.source}</td>
                    <td className="py-2.5 text-pulse-muted">{row.tokens}</td>
                    <td className="py-2.5">
                      <span className="badge bg-pulse-accent/15 text-pulse-accent">
                        {row.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      default:
        return (
          <>
            <StatCards data={data} />
            <ChartsRow data={data} />
            <ThemeCards data={data} />
            <FeedAndRecommendations data={data} />
            <DeliveryAndAudit data={data} />
            <ReportPreview data={data} />
          </>
        );
    }
  };

  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar active={activeNav} onNavigate={setActiveNav} />
      <div className="flex h-screen min-w-0 flex-1 flex-col overflow-hidden">
        <Header
          data={data}
          onGenerate={handleGenerate}
          onOpenDoc={handleOpenDoc}
          generating={generating}
          openingDoc={openingDoc}
        />
        {error && (
          <div className="shrink-0 border-b border-pulse-amber/30 bg-pulse-amber/10 px-6 py-2 text-xs text-pulse-amber">
            API unavailable ({error}) — showing cached fallback data
          </div>
        )}
        {toast && (
          <div
            className={`shrink-0 border-b px-6 py-2 text-xs whitespace-pre-line ${
              toast.type === "ok"
                ? "border-pulse-accent/30 bg-pulse-accent/10 text-pulse-accent"
                : "border-pulse-red/30 bg-pulse-red/10 text-pulse-red"
            }`}
          >
            {toast.msg}
          </div>
        )}
        <main className="min-h-0 flex-1 overflow-y-auto p-5">
          <div className="space-y-5">{renderMain()}</div>
        </main>
      </div>
    </div>
  );
}
