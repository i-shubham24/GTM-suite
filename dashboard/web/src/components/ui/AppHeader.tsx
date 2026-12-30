import type { ReactNode } from "react";
import PillNav, { type PillNavProps } from "./PillNav";
import { cx } from "./utils";

export interface AppHeaderProps {
  /** Logo and product name on the left. */
  brand: ReactNode;
  nav?: PillNavProps;
  /** Right side: round icon buttons and the user avatar. */
  actions?: ReactNode;
  className?: string;
}

/** Page header: logo left, plain text pill nav in the middle, round icon buttons and avatar right. */
export default function AppHeader({ brand, nav, actions, className }: AppHeaderProps) {
  return (
    <header className={cx("flex flex-wrap items-center gap-x-6 gap-y-3", className)}>
      <div className="flex shrink-0 items-center gap-2.5">{brand}</div>
      {nav && <PillNav {...nav} className={cx("order-last w-full lg:order-none lg:w-auto lg:flex-1 lg:flex lg:justify-center", nav.className)} />}
      {actions && <div className="ml-auto flex items-center gap-2.5 lg:ml-0">{actions}</div>}
    </header>
  );
}
