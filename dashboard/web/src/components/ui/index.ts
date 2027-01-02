/**
 * Shared UI kit (light = main theme look, dark = frozen tokens from globals.css).
 * Import from "@/components/ui".
 */

export { default as AccountPicker } from "./AccountPicker";
export type { AccountPickerProps, ComposerAccount } from "./AccountPicker";

export { default as AppHeader } from "./AppHeader";
export type { AppHeaderProps } from "./AppHeader";

export { default as Avatar, initialsFrom, BADGE_TONE } from "./Avatar";
export type { AvatarData, AvatarProps, AvatarSize, BadgeTone } from "./Avatar";

export { default as AvatarSelect } from "./AvatarSelect";
export type { AvatarSelectOption, AvatarSelectProps, PersonOption, TeamOption } from "./AvatarSelect";

export { default as AvatarStack } from "./AvatarStack";
export type { AvatarStackProps } from "./AvatarStack";

export { default as Button } from "./Button";
export type { ButtonProps, ButtonVariant } from "./Button";

export { default as Card } from "./Card";
export type { CardProps } from "./Card";

export { default as CharCounter, countChars } from "./CharCounter";
export type { CharCounterProps } from "./CharCounter";

export { default as ComposerBlock } from "./ComposerBlock";
export type { ComposerBlockProps } from "./ComposerBlock";

export { default as ConnectorLines, elbowPath } from "./ConnectorLines";
export type { ConnectorLink, ConnectorLinesProps, ConnectorTone } from "./ConnectorLines";

export { default as DataTable } from "./DataTable";
export type { DataColumn, DataTableProps } from "./DataTable";

export { default as EmptyState } from "./EmptyState";
export type { EmptyStateProps } from "./EmptyState";

export { default as HalfDonutGauge } from "./HalfDonutGauge";
export type { GaugeTone, HalfDonutGaugeProps } from "./HalfDonutGauge";

export { default as IconCircleButton } from "./IconCircleButton";
export type { IconCircleButtonProps, IconCircleSize, IconCircleVariant } from "./IconCircleButton";

export { default as KanbanColumn } from "./KanbanColumn";
export type { KanbanColumnProps } from "./KanbanColumn";

export { default as ModalForm } from "./ModalForm";
export type { ModalFormProps } from "./ModalForm";

export { default as OverflowMenu } from "./OverflowMenu";
export type { MenuItem, OverflowMenuProps } from "./OverflowMenu";

export { default as Panel } from "./Panel";
export type { PanelProps } from "./Panel";

export { default as PillNav } from "./PillNav";
export type { PillNavItem, PillNavProps } from "./PillNav";

export { default as PillTabs } from "./PillTabs";
export type { PillTab, PillTabsProps } from "./PillTabs";

export { PLATFORM_LABELS, PLATFORM_LIMITS, PlatformGlyph } from "./platforms";
export type { Platform, PlatformGlyphProps } from "./platforms";

export { default as PreviewCard } from "./PreviewCard";
export type { PreviewCardProps } from "./PreviewCard";

export { default as RowCard } from "./RowCard";
export type { RowCardProps } from "./RowCard";

export { default as SelectField } from "./SelectField";
export type { SelectFieldProps, SelectOption } from "./SelectField";

export { default as StatusPill } from "./StatusPill";
export type { StatusPillProps, StatusTone } from "./StatusPill";

export { default as StepColumn } from "./StepColumn";
export type { StepColumnProps } from "./StepColumn";

export { default as TaskCard } from "./TaskCard";
export type { TaskCardProps, TaskItem, TaskStatus } from "./TaskCard";

export { default as TextField, FIELD_SURFACE } from "./TextField";
export type { TextAreaFieldProps, TextFieldProps } from "./TextField";

export { default as TileGrid } from "./TileGrid";
export type { Tile, TileGridProps } from "./TileGrid";

export { Toast, ToastViewport, useToasts } from "./Toast";
export type { ToastData, ToastProps, ToastTone, ToastViewportProps } from "./Toast";

export { default as WorkflowBoard, TeamStrip, WORKFLOW_STEPS } from "./WorkflowBoard";
export type { TeamMember, WorkflowBoardProps, WorkflowStep } from "./WorkflowBoard";

export { cx, FOCUS_RING, MOTION, OBSIDIAN_FILL } from "./utils";

export { PILLAR_TINT, TAB_TINTS, TINT_BG, type Tint } from "./utils";
