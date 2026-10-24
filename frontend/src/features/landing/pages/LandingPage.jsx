import { useEffect } from "react";
import { Link } from "react-router";
import { ArrowRight, FileText, LogIn, RefreshCw } from "lucide-react";
import { Button } from "@/shared/components/ui/button";
import gulodLogo from "@/assets/images/gulodLogo.png";
import gulodBG from "@/assets/images/gulodBG.jpg";
import { useLanding } from "../hooks/useLanding";
import "../landing.css";

export default function LandingPage() {
  const { data: content, isPending, isError, refetch } = useLanding();

  useEffect(() => {
    const previous = document.title;
    document.title = content
      ? `${content.page_title} | Docuchain`
      : "Docuchain";
    return () => {
      document.title = previous;
    };
  }, [content]);

  return (
    <div className="landing">
      <header className="landing-header">
        <Link to="/" className="landing-brand" aria-label="Docuchain home">
          <img src={content?.logo_url || gulodLogo} alt="" />
          <span>
            Docuchain
            <span className="landing-school">
              {content?.page_title || "Gulod National Highschool"}
            </span>
          </span>
        </Link>
        <Link to="/admin/login" className="landing-staff">
          <LogIn size={16} /> Staff sign in
        </Link>
      </header>

      {isPending || !content ? (
        <main className="landing-status" aria-live="polite">
          <h1>
            {isError
              ? "The homepage is temporarily unavailable."
              : "Loading Docuchain..."}
          </h1>
          {isError && (
            <Button onClick={() => refetch()} variant="outline">
              <RefreshCw size={16} /> Try again
            </Button>
          )}
          <Link to="/requestor/login">
            Requestor sign in <ArrowRight size={16} />
          </Link>
        </main>
      ) : (
        <>
          <main>
            <section className="landing-hero">
              <img
                className="landing-hero-image"
                src={content.hero_image_url || gulodBG}
                alt={content.hero_image_alt}
                fetchPriority="high"
              />
              <div className="landing-hero-shade" />
              <div className="landing-hero-content">
                <p className="landing-eyebrow">
                  <FileText size={16} /> {content.page_title}
                </p>
                <h1>{content.headline}</h1>
                <p className="landing-introduction">{content.introduction}</p>
                <div className="landing-actions">
                  <a className="landing-primary" href={content.primary_href}>
                    {content.primary_label}
                    <ArrowRight size={18} />
                  </a>
                  <a
                    className="landing-secondary"
                    href={content.secondary_href}
                  >
                    {content.secondary_label}
                    <ArrowRight size={18} />
                  </a>
                </div>
              </div>
            </section>
            <section
              className="landing-information"
              aria-labelledby="landing-information-title"
            >
              <p className="landing-kicker">DOCUCHAIN</p>
              <h2 id="landing-information-title">{content.sections_title}</h2>
              <div className="landing-sections">
                {content.sections.map((section, index) => (
                  <article key={index}>
                    <span className="landing-number">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <h3>{section.title}</h3>
                    <p>{section.text}</p>
                  </article>
                ))}
              </div>
            </section>
          </main>
          <footer className="landing-footer">
            <p>{content.footer}</p>
            <Link to="/requestor/login">
              Requestor portal <ArrowRight size={16} />
            </Link>
          </footer>
        </>
      )}
    </div>
  );
}
