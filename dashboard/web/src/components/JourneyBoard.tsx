"use client";

import { useMemo, useState } from "react";
import { Plus, Radar, Upload } from "lucide-react";
import type { DomainId } from "@/lib/navigation";
import {
  IconCircleButton,
  WorkflowBoard,
  type ConnectorLink,
  type TeamMember,
  type Tile,
  type WorkflowStep,
} from "@/components/ui";

interface JourneyBoardProps {
  totalIngested: number;
  filteredOut: number;
  qualifiedCount: number;
  pendingCount: number;
  executedCount: number;
  dealsCount: number;
  partnersCount: number;
  busy: boolean;
  onRunDemoScan: () => void;
  onRunLiveScan: () => void;
  onOpenCapture: () => void;
  onNavigate: (domain: DomainId, subOption?: string) => void;
}

const HELPERS = {
  finder: { name: "Finder helper", initials: "FH" },
  checker: { name: "Scoring helper", initials: "SH" },
  writer: { name: "Writing helper", initials: "WH" },
  team: { name: "Our team", initials: "OT" },
  sender: { name: "Sending helper", initials: "SE" },
  tracker: { name: "Tracking helper", initials: "TH" },
  partners: { name: "Partner desk", initials: "PD" },
};

export default function JourneyBoard({
  totalIngested,
  filteredOut,
  qualifiedCount,
  pendingCount,
  executedCount,
  dealsCount,
  partnersCount,
  busy,
  onRunDemoScan,
  onRunLiveScan,
  onOpenCapture,
  onNavigate,
}: JourneyBoardProps) {
  const [selectedAction, setSelectedAction] = useState<string>("approve");

  const actionTiles = [
    { id: "approve", label: "Open inbox", onClick: () => onNavigate("inbox", "queue") },
    { id: "demo", label: "Load sample data", onClick: onRunDemoScan },
    { id: "capture", label: "Communities", onClick: () => onNavigate("qa_websites", "capture") },
    { id: "content", label: "Content", onClick: () => onNavigate("content", "miner") },
    { id: "outbound", label: "Outbound", onClick: () => onNavigate("outbound", "scraping") },
    { id: "crm", label: "Deals and 20% share", onClick: () => onNavigate("deals", "crm") },
  ];
  const tiles: Tile[] = actionTiles.map(({ id, label }) => ({ id, label }));

  const team: TeamMember[] = [
    { ...HELPERS.finder, count: totalIngested || undefined, tone: "periwinkle" },
    { ...HELPERS.checker, count: qualifiedCount || undefined, tone: "periwinkle" },
    { ...HELPERS.team, count: pendingCount || undefined, tone: pendingCount > 0 ? "coral" : "periwinkle" },
    { ...HELPERS.sender, count: executedCount || undefined, tone: "periwinkle" },
    { ...HELPERS.tracker, count: dealsCount || undefined, tone: "periwinkle" },
    { ...HELPERS.partners, count: partnersCount || undefined, tone: "periwinkle" },
  ];

  const steps: WorkflowStep[] = useMemo(
    () => [
      {
        id: "find",
        label: "Find",
        tasks: [
          {
            id: "found",
            title: `${totalIngested} posts and leads found across communities, content and job sites`,
            owner: HELPERS.finder,
            status: "done",
          },
        ],
      },
      {
        id: "check",
        label: "Check",
        tasks: [
          { id: "fits", title: `${qualifiedCount} good fits, scored 7 or more out of 10`, owner: HELPERS.checker, status: "done" },
          { id: "filtered", title: `${filteredOut} low fit items set aside`, owner: HELPERS.checker, status: "done" },
        ],
      },
      {
        id: "write",
        label: "Write",
        tasks: [
          {
            id: "drafts",
            title: `${qualifiedCount} helpful replies drafted with case study proof`,
            owner: HELPERS.writer,
            status: qualifiedCount > 0 ? "done" : "scheduled",
          },
        ],
      },
      {
        id: "approve",
        label: "Approve",
        tasks: [
          {
            id: "review",
            title: `${pendingCount} drafts waiting for a person to approve`,
            owner: HELPERS.team,
            status: pendingCount > 0 ? "waiting" : "done",
            emphasis: pendingCount > 0,
          },
        ],
      },
      {
        id: "send",
        label: "Send",
        tasks: [
          {
            id: "sent",
            title: `${executedCount} sent or copied to post by hand`,
            owner: HELPERS.sender,
            status: executedCount > 0 ? "done" : "scheduled",
          },
        ],
      },
      {
        id: "track",
        label: "Track",
        tasks: [
          {
            id: "deals",
            title: `${dealsCount} deals in progress`,
            owner: HELPERS.tracker,
            status: dealsCount > 0 ? "scheduled" : "done",
          },
        ],
      },
      {
        id: "learn",
        label: "Learn",
        tasks: [
          {
            id: "partners",
            title: `${partnersCount} partners sharing 20% of the deal`,
            owner: HELPERS.partners,
            status: "done",
          },
        ],
      },
    ],
    [totalIngested, filteredOut, qualifiedCount, pendingCount, executedCount, dealsCount, partnersCount],
  );

  const connectors: ConnectorLink[] = [
    { from: "find:found", to: "check:fits", tone: "done" },
    { from: "check:fits", to: "write:drafts", tone: "done" },
    { from: "write:drafts", to: "approve:review", tone: "done" },
    { from: "approve:review", to: "send:sent", tone: pendingCount > 0 ? "blocked" : "done" },
    { from: "send:sent", to: "track:deals", tone: "done" },
    { from: "track:deals", to: "learn:partners", tone: "done" },
  ];

  const openTask = (taskId: string) => {
    const key = taskId.split(":").pop() ?? taskId;
    if (key === "found" || key === "fits" || key === "filtered") onNavigate("qa_websites", "capture");
    else if (key === "drafts" || key === "review" || key === "sent") onNavigate("inbox", "queue");
    else if (key === "deals" || key === "partners") onNavigate("deals", "crm");
  };

  return (
    <WorkflowBoard
      title="Workflow overview"
      subtitle="Find, check, write, approve, send, track and learn"
      steps={steps}
      team={team}
      connectors={connectors}
      tiles={tiles}
      selectedTile={selectedAction}
      tilesLabel="Next actions"
      onSelectTile={(id) => {
        if (busy) return;
        const tile = actionTiles.find((t) => t.id === id);
        if (!tile) return;
        setSelectedAction(tile.id);
        tile.onClick();
      }}
      onOpenTask={openTask}
      actions={
        <>
          <IconCircleButton icon={Plus} label="Capture a thread" onClick={onOpenCapture} />
          <IconCircleButton icon={Upload} label="Load sample data" disabled={busy} onClick={onRunDemoScan} />
          <IconCircleButton icon={Radar} label="Check live sources now" disabled={busy} onClick={onRunLiveScan} />
        </>
      }
    />
  );
}
