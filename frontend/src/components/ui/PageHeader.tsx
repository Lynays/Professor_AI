import { Link } from "react-router-dom";
import { ArrowLeft, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import ThemeSwitcher from "./ThemeSwitcher";
export default function PageHeader({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <header className="pageHeader">
      <div className="pageTopBar">
        <Link className="backLink" to="/lecture">
          <ArrowLeft size={16} />
          返回课程
        </Link>
        <ThemeSwitcher />
      </div>
      <div className="pageHeading">
        <div>
          <span className="eyebrow">
            <Sparkles size={14} /> PROFESSOR AI
          </span>
          <h1>{title}</h1>
          <p className="muted">{description}</p>
        </div>
        {children}
      </div>
    </header>
  );
}
