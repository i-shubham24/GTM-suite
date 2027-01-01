"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, FileText, Plus, Search, Sparkles, Video, X } from "lucide-react";
import { Button, EmptyState, ModalForm, Panel, PillTabs, SelectField, StatusPill, TextField } from "@/components/ui";
import contentApi, { type ContentTopic } from "./contentApi";
import { errorText, Notice, PlatformAvatar, ScorePill, TruthChips, type PushToast } from "./shared";

interface Props {
  clientId: string;
  toast: PushToast;
  refreshKey: number;
  onChanged: () => void;
  onWriteScript: (topic: ContentTopic) => void;
  onWritePost: (topic: ContentTopic) => void;
}

const EVIDENCE_LABEL: Record<string, string> = {
  buyer_question: "Buyer question",
  competitor_winner: "Competitor winner",
  keyword_demand: "Keyword demand",
  operator_note: "Team note",
};

export default function TopicsTab({ clientId, toast, refreshKey, onChanged, onWriteScript, onWritePost }: Props) {
  const [topics, setTopics] = useState<ContentTopic[] | null>(null);
  const [week, setWeek] = useState("");
  const [filter, setFilter] = useState<"all" | "picked" | "suggested" | "used" | "skipped">("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [trendWarnings, setTrendWarnings] = useState<string[]>([]);
  const [addOpen, setAddOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newChannel, setNewChannel] = useState("youtube");
  const [newNote, setNewNote] = useState("");
  const [trendNiche, setTrendNiche] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await contentApi.topics(clientId);
      setTopics(res.topics);
      setWeek(res.week);
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [clientId]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const rank = async () => {
    setBusy(true);
    try {
      const res = await contentApi.rankTopics(clientId, 10);
      toast({
        title: "Topics ranked",
        message: res.summary,
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Ranking failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const pickTop3 = async () => {
    setBusy(true);
    try {
      const res = await contentApi.pickTopics(clientId, { auto_top: 3 });
      toast({
        title: `Picked ${res.picked.length} topic(s)`,
        message: "Ready for scripts and written posts.",
        tone: "done",
      });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not pick topics", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const findTrending = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await contentApi.discoverTrending(clientId, { niche: trendNiche.trim(), limit: 6 });
      setTopics(res.topics);
      setTrendWarnings(res.warnings ?? []);
      toast({
        title: `Found ${res.added_count} trending topic(s)`,
        message: res.warnings[0] || "Live web search added fresh ideas.",
        tone: res.mode === "real" ? "done" : "waiting",
      });
      onChanged();
    } catch (e) {
      setError(errorText(e));
      toast({ title: "Trend search failed", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const togglePick = async (topic: ContentTopic) => {
    setBusy(true);
    try {
      await contentApi.pickTopics(clientId, { topic_ids: [topic.id] });
      toast({ title: "Topic picked", tone: "done" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not pick topic", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const skip = async (topic: ContentTopic) => {
    setBusy(true);
    try {
      await contentApi.skipTopic(clientId, topic.id);
      toast({ title: "Topic skipped", tone: "info" });
      await load();
      onChanged();
    } catch (e) {
      toast({ title: "Could not skip topic", message: errorText(e), tone: "waiting" });
    } finally {
      setBusy(false);
    }
  };

  const filtered = (topics ?? []).filter((t) => (filter === "all" ? true : t.status === filter));
  const counts = {
    all: topics?.length ?? 0,
    picked: (topics ?? []).filter((t) => t.status === "picked").length,
    suggested: (topics ?? []).filter((t) => t.status === "suggested").length,
    used: (topics ?? []).filter((t) => t.status === "used").length,
    skipped: (topics ?? []).filter((t) => t.status === "skipped").length,
  };

  return (
    <Panel
      title="Topics & Questions"
      subtitle={
        week
          ? `Week ${week}. Ranked from real buyer questions, competitor outliers, and past post performance.`
          : "Ranked from real buyer questions, competitor outliers, and past post performance."
      }
      center={
        <PillTabs
          label="Topic status filter"
          size="sm"
          active={filter}
          onChange={(id) => setFilter(id as typeof filter)}
          tabs={[
            { id: "all", label: "All", count: counts.all },
            { id: "picked", label: "Picked", count: counts.picked },
            { id: "suggested", label: "Suggested", count: counts.suggested },
            { id: "used", label: "Used", count: counts.used },
            { id: "skipped", label: "Skipped", count: counts.skipped },
          ]}
        />
      }
      actions={
        <>
          <Button size="sm" variant="secondary" icon={Plus} onClick={() => setAddOpen(true)}>
            Add topic
          </Button>
          <Button size="sm" variant="secondary" disabled={busy || counts.suggested === 0} onClick={() => void pickTop3()}>
            Pick top 3
          </Button>
          <Button size="sm" icon={Sparkles} disabled={busy} onClick={() => void rank()}>
            {busy ? "Ranking..." : "Rank weekly topics"}
          </Button>
        </>
      }
    >
      {error && <Notice tone="warning">{error}</Notice>}
      {trendWarnings.length > 0 && (
        <Notice tone="warning">
          {trendWarnings.map((w) => (
            <span key={w} className="block">
              {w}
            </span>
          ))}
        </Notice>
      )}

      <div className="mb-4 flex flex-wrap items-end gap-2 rounded-[22px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass)] p-3.5">
        <div className="min-w-[220px] flex-1">
          <TextField
            label="Find trending topics on the web (optional niche or keyword)"
            value={trendNiche}
            onChange={(e) => setTrendNiche(e.target.value)}
            placeholder="e.g. freelance product engineering, AI agency delivery, startup hiring"
          />
        </div>
        <Button size="sm" variant="secondary" icon={Search} disabled={busy} onClick={() => void findTrending()}>
          {busy ? "Searching..." : "Find trending topics"}
        </Button>
      </div>

      {topics && filtered.length === 0 ? (
        <EmptyState
          icon={Sparkles}
          title={topics.length === 0 ? "No topics ranked for this week yet" : "No topics match this filter"}
          description={
            topics.length === 0
              ? "Rank weekly topics from your Communities buyer questions and competitor outliers, or add a topic by hand."
              : "Switch the filter above or rank fresh weekly topics."
          }
          action={topics.length === 0 ? { label: "Rank weekly topics", onClick: () => void rank() } : undefined}
        />
      ) : (
        <ul className="space-y-3">
          {filtered.map((t) => (
            <li key={t.id} className="glass-card rounded-[24px] p-4">
              <div className="flex flex-wrap items-start gap-3">
                <PlatformAvatar platform={t.channel} label={t.channel} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-semibold text-[var(--gtm-ink)]">{t.topic}</p>
                    <StatusPill tone={t.status === "picked" || t.status === "used" ? "done" : t.status === "skipped" ? "neutral" : "waiting"} size="sm">
                      {t.status}
                    </StatusPill>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[var(--gtm-muted)]">
                    <TruthChips origin={t.origin} aiMode={t.ai_mode} />
                    <span>Keyword demand: {t.keyword_mode}</span>
                    {t.learned_bonus !== 0 && (
                      <span>Past performance nudge: {t.learned_bonus > 0 ? `+${t.learned_bonus}` : t.learned_bonus}</span>
                    )}
                    {t.rejections.length > 0 && (
                      <span className="text-[var(--gtm-ink)] font-medium">
                        Rejections: {t.rejections.length}
                      </span>
                    )}
                  </div>
                </div>
                <ScorePill score={t.score} />
              </div>

              {t.evidence.length > 0 && (
                <ul className="mt-3 space-y-1.5 sm:pl-12">
                  {t.evidence.slice(0, 4).map((ev, idx) => (
                    <li
                      key={`${ev.kind}-${idx}`}
                      className="rounded-[16px] border border-[var(--gtm-hairline)] bg-[var(--gtm-glass-strong)] px-3 py-2 text-xs text-[var(--gtm-ink)]"
                    >
                      <span className="font-semibold text-[var(--gtm-muted)]">
                        {EVIDENCE_LABEL[ev.kind] ?? ev.kind}:{" "}
                      </span>
                      {ev.text}
                      {ev.multiplier ? ` (${ev.multiplier}x median)` : ""}
                    </li>
                  ))}
                </ul>
              )}

              <div className="mt-3 flex flex-wrap gap-2 sm:pl-12">
                {t.status === "suggested" && (
                  <Button size="sm" variant="secondary" icon={Check} disabled={busy} onClick={() => void togglePick(t)}>
                    Pick topic
                  </Button>
                )}
                <Button size="sm" icon={Video} onClick={() => onWriteScript(t)}>
                  Write video script
                </Button>
                <Button size="sm" variant="secondary" icon={FileText} onClick={() => onWritePost(t)}>
                  Draft written post
                </Button>
                {t.status !== "skipped" && (
                  <Button size="sm" variant="ghost" icon={X} disabled={busy} onClick={() => void skip(t)}>
                    Skip
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      <ModalForm
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Add a custom topic"
        description="Add a buyer question or idea to this week's picked topics."
        submitLabel="Add topic"
        submitDisabled={busy || !newTitle.trim()}
        onSubmit={async () => {
          setBusy(true);
          try {
            await contentApi.addTopic(clientId, { title: newTitle.trim(), channel: newChannel, note: newNote.trim() });
            toast({ title: "Topic added", tone: "done" });
            setNewTitle("");
            setNewNote("");
            setAddOpen(false);
            await load();
            onChanged();
          } catch (e) {
            toast({ title: "Could not add topic", message: errorText(e), tone: "waiting" });
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="space-y-4">
          <TextField
            label="Topic or buyer question"
            value={newTitle}
            onChange={(e) => setNewTitle(e.target.value)}
            placeholder="Why Shopify checkouts slow down after adding upsell apps"
          />
          <SelectField
            label="Primary channel"
            value={newChannel}
            onChange={setNewChannel}
            options={[
              { value: "youtube", label: "YouTube" },
              { value: "tiktok", label: "TikTok" },
              { value: "instagram", label: "Instagram" },
              { value: "linkedin", label: "LinkedIn" },
              { value: "x", label: "X" },
              { value: "facebook", label: "Facebook" },
            ]}
          />
          <TextField
            label="Context or evidence note"
            multiline
            rows={3}
            value={newNote}
            onChange={(e) => setNewNote(e.target.value)}
            placeholder="Asked during onboarding call this week."
          />
        </div>
      </ModalForm>
    </Panel>
  );
}
