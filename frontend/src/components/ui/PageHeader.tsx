import { Link } from "react-router-dom";
import { ArrowLeft, Menu } from "lucide-react";
import type { ReactNode } from "react";
import ThemeSwitcher from "./ThemeSwitcher";
import { useAppShell } from "../../layouts/appShellContext";

export default function PageHeader({
  title,
  description,
  eyebrow = "PROFESSOR AI",
  children,
}: {
  title: string;
  description: string;
  eyebrow?: string;
  children?: ReactNode;
}) {
  const { insideShell, openMobileNav } = useAppShell();

  return (
    <header className="pageHeader">
      <div className="pageTopBar">
        <div style={{ display: "inline-flex", alignItems: "center", gap: "8px" }}>
          {insideShell && (
            <button
              type="button"
              className="iconButton mobileOnlyBtn"
              aria-label="打开课程目录"
              onClick={openMobileNav}
            >
              <Menu size={17} />
            </button>
          )}
          <Link className="backLink" to="/lecture">
            <ArrowLeft size={15} />
            返回课程
          </Link>
        </div>
        {!insideShell && <ThemeSwitcher compact />}
      </div>
      <div className="pageHeading">
        <div>
          <span className="eyebrow">{eyebrow}</span>
          <h1>{title}</h1>
          <p className="muted">{description}</p>
        </div>
        {children}
      </div>
    </header>
  );
}
