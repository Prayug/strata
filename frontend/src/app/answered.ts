/* A question to the assistant can take minutes, and other pages are open meanwhile. When one ends, a line says how it ended and opens it. */
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { Conversation } from "@/pages/v12/api";
import { useWork, type WorkItem } from "./work";

const short = (s: string) => (s.length > 70 ? `${s.slice(0, 68).trimEnd()}…` : s);
const isOpen = (w: WorkItem) => window.location.pathname === w.href;

export function useAnswered(): void {
  const active = useWork().data?.active, nav = useNavigate(), asked = useRef<WorkItem[]>([]);
  useEffect(() => {
    if (!active) return;
    // a question the owner stopped needs no word: they know
    const over = asked.current.filter((w) => w.status !== "stopping" && !active.some((x) => x.id === w.id) && !isOpen(w));
    asked.current = active.filter((w) => w.kind === "question" && w.href);
    for (const w of over) void api.get<Conversation>(`/api/ask/${w.href!.split("/").pop()}`).then((c) => {
      const how = c.turns.at(-1)?.status;
      if (how === "running" || isOpen(w)) return;
      const open = { action: { label: "Open", onClick: () => nav(w.href!) }, duration: 12_000 };
      if (how === "done") toast.success(`Answered: “${short(w.title)}”`, open); else toast.error(`Not answered: “${short(w.title)}”`, open);
    }, () => { /* the conversation is in the Library either way */ });
  }, [active, nav]);
}
