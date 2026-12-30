import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  FlaskConical,
  Gauge,
  Layers,
  Star,
  Trophy,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useLiveInvalidation } from "../hooks";

const nav = [
  { to: "/", label: "Dashboard", icon: Gauge, end: true },
  { to: "/runs", label: "Runs", icon: Activity },
  { to: "/recipes", label: "Recipes", icon: FlaskConical },
  { to: "/suites", label: "Suite", icon: Layers },
  { to: "/rate", label: "Rate", icon: Star },
  { to: "/leaderboard", label: "Leaderboard", icon: Trophy },
];

export default function Layout() {
  const live = useLiveInvalidation();
  return (
    <div className="min-h-screen bg-[#f4f4f2] text-stone-900">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-56 flex-col bg-stone-950 text-stone-200 md:flex">
        <div className="px-5 pb-4 pt-6">
          <div className="text-[11px] font-semibold uppercase tracking-[0.2em] text-stone-500">atlas</div>
          <div className="text-lg font-semibold tracking-tight text-white">llm-bench</div>
        </div>
        <nav className="flex flex-1 flex-col gap-0.5 px-3 py-2">
          {nav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive ? "bg-stone-800 text-white" : "text-stone-400 hover:bg-stone-900 hover:text-stone-100"
                }`
              }
            >
              <item.icon size={16} />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-stone-800 px-4 py-3 text-[11px] text-stone-500">
          <div className="flex items-center gap-1.5">
            {live === "connected" ? <Wifi size={12} className="text-emerald-400" /> : <WifiOff size={12} className="text-amber-400" />}
            {live === "connected" ? "Live updates connected" : "Reconnecting…"}
          </div>
        </div>
      </aside>
      <div className="md:pl-56">
        <div className="flex items-center gap-2 border-b border-stone-200 bg-white px-4 py-2 md:hidden">
          <span className="font-semibold">llm-bench</span>
          <div className="ml-auto flex gap-2 overflow-x-auto">
            {nav.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `rounded-md px-2 py-1 text-xs ${isActive ? "bg-stone-900 text-white" : "text-stone-600"}`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </div>
        </div>
        <main className="mx-auto max-w-[1500px] px-4 py-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
