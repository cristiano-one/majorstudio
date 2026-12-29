"use client";

import Link from "next/link";
import {
  useEffect,
  useRef,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
} from "react";

import { AnimatedCounter } from "@/components/landing/animated-counter";
import { useI18n } from "@/components/i18n-provider";
import { getScrollProgress, getTiltFromPointer } from "@/lib/landing-motion";

function revealDelay(index: number, stepMs = 70): CSSProperties {
  return { "--reveal-delay": `${index * stepMs}ms` } as CSSProperties;
}

export default function LandingPage() {
  const { t } = useI18n();
  const landingRef = useRef<HTMLElement>(null);
  const progressRef = useRef<HTMLSpanElement>(null);
  const reducedMotionRef = useRef(false);

  useEffect(() => {
    const root = landingRef.current;
    if (!root) return;

    const reduceMotion =
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    reducedMotionRef.current = reduceMotion;
    if (reduceMotion) return;

    const progressBar = progressRef.current;
    let scrollFrame = 0;
    const updateProgress = () => {
      scrollFrame = 0;
      if (!progressBar) return;
      const progress = getScrollProgress(
        window.scrollY,
        document.documentElement.scrollHeight,
        window.innerHeight,
      );
      progressBar.style.transform = `scaleX(${progress.toFixed(4)})`;
    };
    const requestProgressUpdate = () => {
      if (scrollFrame) return;
      scrollFrame = window.requestAnimationFrame(updateProgress);
    };
    updateProgress();
    window.addEventListener("scroll", requestProgressUpdate, { passive: true });
    window.addEventListener("resize", requestProgressUpdate);

    const revealElements = Array.from(
      root.querySelectorAll<HTMLElement>("[data-reveal]"),
    );
    let observer: IntersectionObserver | null = null;

    if (revealElements.length > 0 && "IntersectionObserver" in window) {
      revealElements.forEach((element) => {
        element.classList.remove("reveal-pending");
      });

      observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const target = entry.target as HTMLElement;
            target.classList.remove("reveal-pending");
            target.classList.add("reveal-inview");
            observer?.unobserve(target);
          });
        },
        { threshold: 0.12, rootMargin: "0px 0px -8% 0px" },
      );

      const viewportTrigger = window.innerHeight * 0.92;
      revealElements.forEach((element) => {
        const rect = element.getBoundingClientRect();
        const alreadyVisible = rect.top < viewportTrigger && rect.bottom > 0;
        if (alreadyVisible) {
          element.classList.add("reveal-inview");
          return;
        }
        element.classList.add("reveal-pending");
        observer?.observe(element);
      });
    }

    return () => {
      window.cancelAnimationFrame(scrollFrame);
      window.removeEventListener("scroll", requestProgressUpdate);
      window.removeEventListener("resize", requestProgressUpdate);
      observer?.disconnect();
      revealElements.forEach((element) => {
        element.classList.remove("reveal-pending");
      });
    };
  }, []);

  const handleHeroPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (reducedMotionRef.current || event.pointerType !== "mouse") return;
    const rect = event.currentTarget.getBoundingClientRect();
    const tilt = getTiltFromPointer(rect, event.clientX, event.clientY);
    event.currentTarget.style.setProperty("--tilt-x", tilt.x.toFixed(3));
    event.currentTarget.style.setProperty("--tilt-y", tilt.y.toFixed(3));
  };

  const handleHeroPointerLeave = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.currentTarget.style.setProperty("--tilt-x", "0");
    event.currentTarget.style.setProperty("--tilt-y", "0");
  };

  const features = [
    {
      tag: t("landing.feature.agenda.tag"),
      title: t("landing.feature.agenda.title"),
      description: t("landing.feature.agenda.description"),
      points: [
        t("landing.feature.agenda.point1"),
        t("landing.feature.agenda.point2"),
        t("landing.feature.agenda.point3"),
      ],
    },
    {
      tag: t("landing.feature.ai.tag"),
      title: t("landing.feature.ai.title"),
      description: t("landing.feature.ai.description"),
      points: [
        t("landing.feature.ai.point1"),
        t("landing.feature.ai.point2"),
        t("landing.feature.ai.point3"),
      ],
    },
    {
      tag: t("landing.feature.finance.tag"),
      title: t("landing.feature.finance.title"),
      description: t("landing.feature.finance.description"),
      points: [
        t("landing.feature.finance.point1"),
        t("landing.feature.finance.point2"),
        t("landing.feature.finance.point3"),
      ],
    },
    {
      tag: t("landing.feature.records.tag"),
      title: t("landing.feature.records.title"),
      description: t("landing.feature.records.description"),
      points: [
        t("landing.feature.records.point1"),
        t("landing.feature.records.point2"),
        t("landing.feature.records.point3"),
      ],
    },
  ];

  const segments = [
    {
      icon: "✚",
      title: t("landing.segments.clinics.title"),
      text: t("landing.segments.clinics.text"),
    },
    {
      icon: "◇",
      title: t("landing.segments.podology.title"),
      text: t("landing.segments.podology.text"),
    },
    {
      icon: "✂",
      title: t("landing.segments.salons.title"),
      text: t("landing.segments.salons.text"),
    },
    {
      icon: "◈",
      title: t("landing.segments.barbershops.title"),
      text: t("landing.segments.barbershops.text"),
    },
  ];

  const steps = [
    {
      number: "01",
      title: t("landing.how.step1.title"),
      text: t("landing.how.step1.text"),
    },
    {
      number: "02",
      title: t("landing.how.step2.title"),
      text: t("landing.how.step2.text"),
    },
    {
      number: "03",
      title: t("landing.how.step3.title"),
      text: t("landing.how.step3.text"),
    },
  ];

  const faq = [
    {
      question: t("landing.faq.q1"),
      answer: t("landing.faq.a1"),
    },
    {
      question: t("landing.faq.q2"),
      answer: t("landing.faq.a2"),
    },
    {
      question: t("landing.faq.q3"),
      answer: t("landing.faq.a3"),
    },
    {
      question: t("landing.faq.q4"),
      answer: t("landing.faq.a4"),
    },
  ];

  const weekdays = [
    t("landing.mock.weekday.mon"),
    t("landing.mock.weekday.tue"),
    t("landing.mock.weekday.wed"),
    t("landing.mock.weekday.thu"),
    t("landing.mock.weekday.fri"),
  ];

  const miniScheduleItems = [
    {
      label: t("landing.mock.appointmentAna"),
      status: t("landing.mock.statusConfirmed"),
    },
    {
      label: t("landing.mock.appointmentBia"),
      status: t("landing.mock.statusWaiting"),
    },
    {
      label: t("landing.mock.appointmentLeo"),
      status: t("landing.mock.statusDone"),
    },
  ];

  const financeRows: [string, string, string][] = [
    [t("landing.mock.grossRevenue"), "R$ 28.400", "positive"],
    [t("landing.mock.costsAndFees"), "R$ 4.120", "negative"],
    [t("landing.mock.commissions"), "R$ 5.600", "negative"],
    [t("landing.mock.netProfit"), "R$ 18.680", "total"],
  ];

  return (
    <main className="landing" ref={landingRef}>
      <span className="landing-scroll-progress" aria-hidden="true">
        <span ref={progressRef} />
      </span>
      <header className="landing-nav">
        <Link className="landing-brand" href="/">
          <span className="brand-mark">M</span>
          <span>
            <strong>Major Studio</strong>
            <small>{t("landing.brand.tagline")}</small>
          </span>
        </Link>
        <nav className="landing-links">
          <a href="#recursos">{t("landing.nav.features")}</a>
          <a href="#segmentos">{t("landing.nav.segments")}</a>
          <a href="#como-funciona">{t("landing.nav.howItWorks")}</a>
          <a href="#planos">{t("landing.nav.plans")}</a>
        </nav>
        <div className="landing-nav-actions">
          <Link className="button button-ghost button-small" href="/login">
            {t("landing.nav.login")}
          </Link>
          <Link className="button button-small" href="/cadastro">
            {t("landing.nav.getStarted")}
          </Link>
        </div>
      </header>

      <section className="landing-hero">
        <div className="landing-hero-copy">
          <span className="landing-eyebrow landing-hero-eyebrow">
            {t("landing.hero.eyebrow")}
          </span>
          <h1 className="landing-hero-title">
            <span className="landing-title-line landing-title-line-1">
              <span>{t("landing.hero.titleLine1")}</span>
            </span>
            <span className="landing-title-line landing-title-line-2">
              <span>{t("landing.hero.titleLine2")}</span>
            </span>
          </h1>
          <p className="landing-hero-description">
            {t("landing.hero.description")}
          </p>
          <div className="landing-hero-actions">
            <Link className="button landing-button-large" href="/cadastro">
              {t("landing.hero.createAccount")}
            </Link>
            <a
              className="button button-ghost landing-button-large"
              href="#recursos"
            >
              {t("landing.hero.seeFeatures")}
            </a>
          </div>
          <div className="landing-trust">
            <span>{t("landing.hero.trustNoApp")}</span>
            <span>{t("landing.hero.trustWhatsApp")}</span>
            <span>{t("landing.hero.trustIsolated")}</span>
          </div>
        </div>

        <div
          className="landing-hero-visual"
          aria-hidden="true"
          onPointerMove={handleHeroPointerMove}
          onPointerLeave={handleHeroPointerLeave}
        >
          <div className="landing-hero-aura" />
          <div className="mock-window">
            <div className="mock-topbar">
              <span className="mock-dot" />
              <span className="mock-dot" />
              <span className="mock-dot" />
              <div className="mock-search">{t("landing.mock.search")}</div>
            </div>
            <div className="mock-body">
              <div className="mock-side">
                <div className="mock-brand">M</div>
                <span />
                <span />
                <span />
                <span />
                <span />
              </div>
              <div className="mock-content">
                <div className="mock-greeting">
                  <div>
                    <small>{t("landing.mock.greeting")}</small>
                    <strong>{t("landing.mock.todayAppointments")}</strong>
                  </div>
                  <span className="mock-cta">{t("landing.mock.new")}</span>
                </div>
                <div className="mock-stats">
                  <div>
                    <small>{t("landing.mock.statAgenda")}</small>
                    <strong>
                      <AnimatedCounter value={8} />
                    </strong>
                  </div>
                  <div>
                    <small>{t("landing.mock.statCash")}</small>
                    <strong>
                      <AnimatedCounter value={1840} prefix="R$ " delayMs={480} />
                    </strong>
                  </div>
                  <div>
                    <small>{t("landing.mock.aiName")}</small>
                    <strong>
                      <AnimatedCounter value={14} delayMs={540} />
                    </strong>
                  </div>
                </div>
                <div className="mock-calendar">
                  <div className="mock-calendar-head">
                    <strong>{t("landing.mock.month")}</strong>
                    <span>{t("landing.mock.today")}</span>
                  </div>
                  <div className="mock-week">
                    {weekdays.map((day) => (
                      <small key={day}>{day}</small>
                    ))}
                  </div>
                  <div className="mock-grid">
                    {Array.from({ length: 20 }).map((_, index) => (
                      <span key={index}>
                        {index + 3}
                        {index === 4 ? (
                          <i className="mock-event mock-event-lilac">
                            {t("landing.mock.eventAna")}
                          </i>
                        ) : null}
                        {index === 12 ? (
                          <i className="mock-event mock-event-pink">
                            {t("landing.mock.eventBia")}
                          </i>
                        ) : null}
                        {index === 17 ? (
                          <i className="mock-event mock-event-blue">
                            {t("landing.mock.eventLeo")}
                          </i>
                        ) : null}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
          <div className="landing-floating-card landing-floating-ai">
            <span className="landing-ai-dot">✦</span>
            <div>
              <strong>{t("landing.mock.aiName")}</strong>
              <small>{t("landing.mock.aiQuestion")}</small>
            </div>
            <span className="landing-check">✓</span>
          </div>
          <div className="landing-floating-card landing-floating-sale">
            <small>{t("landing.mock.saleClosed")}</small>
            <strong>R$ 180,00</strong>
            <span>{t("landing.mock.pixConfirmed")}</span>
          </div>
        </div>
      </section>

      <section className="landing-strip" data-reveal="fade">
        <span>{t("landing.strip.title")}</span>
        <strong>{t("landing.strip.aesthetics")}</strong>
        <strong>{t("landing.strip.podology")}</strong>
        <strong>{t("landing.strip.salon")}</strong>
        <strong>{t("landing.strip.barbershop")}</strong>
        <strong>{t("landing.strip.clinic")}</strong>
      </section>

      <section className="landing-section" id="recursos">
        <div className="landing-section-head" data-reveal="up">
          <span className="landing-eyebrow">
            {t("landing.features.eyebrow")}
          </span>
          <h2>{t("landing.features.title")}</h2>
          <p>{t("landing.features.subtitle")}</p>
        </div>

        <div className="landing-feature-list">
          {features.map((feature, index) => (
            <article
              className={`landing-feature ${index % 2 === 1 ? "landing-feature-reverse" : ""}`}
              data-reveal={index % 2 === 0 ? "left" : "right"}
              key={feature.title}
            >
              <div className="landing-feature-copy">
                <span className="landing-tag">{feature.tag}</span>
                <h3>{feature.title}</h3>
                <p>{feature.description}</p>
                <ul>
                  {feature.points.map((point) => (
                    <li key={point}>{point}</li>
                  ))}
                </ul>
                <Link className="landing-inline-link" href="/cadastro">
                  {t("landing.features.moduleCta")}
                </Link>
              </div>
              <div className={`landing-feature-art landing-art-${index}`}>
                {index === 0 ? (
                  <div className="mock-mini-calendar">
                    <div className="mock-mini-head">
                      <strong>{t("landing.mock.todaySchedule")}</strong>
                      <span>{t("landing.mock.appointmentCount")}</span>
                    </div>
                    {miniScheduleItems.map((item, itemIndex) => (
                      <div className="mock-mini-row" key={item.label}>
                        <span>{itemIndex + 1}</span>
                        <div>
                          <strong>{item.label}</strong>
                          <small>{item.status}</small>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : null}
                {index === 1 ? (
                  <div className="mock-chat">
                    <div className="mock-chat-head">
                      <span>✦</span> {t("landing.mock.chatHeader")}
                    </div>
                    <div className="mock-bubble mock-bubble-in">
                      {t("landing.mock.chatIn1")}
                    </div>
                    <div className="mock-bubble mock-bubble-out">
                      {t("landing.mock.chatOut1")}
                    </div>
                    <div className="mock-bubble mock-bubble-in">
                      {t("landing.mock.chatIn2")}
                    </div>
                    <div className="mock-bubble mock-bubble-out">
                      {t("landing.mock.chatOut2")}
                    </div>
                  </div>
                ) : null}
                {index === 2 ? (
                  <div className="mock-finance">
                    <div className="mock-finance-head">
                      <strong>{t("landing.mock.simpleIncomeStatement")}</strong>
                      <span>{t("landing.mock.month")}</span>
                    </div>
                    {financeRows.map(([label, value, kind]) => (
                      <div className={`mock-finance-row ${kind}`} key={label}>
                        <span>{label}</span>
                        <strong>{value}</strong>
                      </div>
                    ))}
                  </div>
                ) : null}
                {index === 3 ? (
                  <div className="mock-record">
                    <div className="mock-record-head">
                      <span>MS</span>
                      <div>
                        <strong>Maria Silva</strong>
                        <small>{t("landing.mock.lastEvolution")}</small>
                      </div>
                      <span className="mock-lock">🔒</span>
                    </div>
                    <p>{t("landing.mock.recordNote")}</p>
                    <div className="mock-record-tags">
                      <span>{t("landing.mock.anamnesis")}</span>
                      <span>{t("landing.mock.photos")}</span>
                      <span>LGPD</span>
                    </div>
                  </div>
                ) : null}
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="landing-section landing-segments" id="segmentos">
        <div className="landing-section-head" data-reveal="up">
          <span className="landing-eyebrow">
            {t("landing.segments.eyebrow")}
          </span>
          <h2>{t("landing.segments.title")}</h2>
          <p>{t("landing.segments.subtitle")}</p>
        </div>
        <div className="landing-segment-grid">
          {segments.map((segment, index) => (
            <article
              className="landing-segment-card"
              data-reveal="up"
              key={segment.title}
              style={revealDelay(index, 70)}
            >
              <span className="landing-segment-icon">{segment.icon}</span>
              <h3>{segment.title}</h3>
              <p>{segment.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="landing-section landing-how" id="como-funciona">
        <div className="landing-section-head" data-reveal="up">
          <span className="landing-eyebrow">{t("landing.how.eyebrow")}</span>
          <h2>{t("landing.how.title")}</h2>
        </div>
        <div className="landing-steps">
          {steps.map((step, index) => (
            <article
              key={step.number}
              data-reveal="up"
              style={revealDelay(index, 90)}
            >
              <span>{step.number}</span>
              <h3>{step.title}</h3>
              <p>{step.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="landing-section landing-pricing" id="planos">
        <div className="landing-section-head" data-reveal="up">
          <span className="landing-eyebrow">
            {t("landing.pricing.eyebrow")}
          </span>
          <h2>{t("landing.pricing.title")}</h2>
          <p>{t("landing.pricing.subtitle")}</p>
        </div>
        <div className="landing-pricing-grid">
          <article
            className="landing-price-card"
            data-reveal="up"
            style={revealDelay(0, 80)}
          >
            <span>{t("landing.pricing.essential.name")}</span>
            <h3>{t("landing.pricing.essential.heading")}</h3>
            <p>{t("landing.pricing.essential.description")}</p>
            <ul>
              <li>{t("landing.pricing.essential.point1")}</li>
              <li>{t("landing.pricing.essential.point2")}</li>
              <li>{t("landing.pricing.essential.point3")}</li>
            </ul>
            <Link className="button button-ghost" href="/cadastro">
              {t("landing.pricing.essential.cta")}
            </Link>
          </article>
          <article
            className="landing-price-card landing-price-highlight"
            data-reveal="up"
            style={revealDelay(1, 80)}
          >
            <span className="landing-tag">{t("landing.pricing.pro.tag")}</span>
            <h3>{t("landing.pricing.pro.name")}</h3>
            <p>{t("landing.pricing.pro.description")}</p>
            <ul>
              <li>{t("landing.pricing.pro.point1")}</li>
              <li>{t("landing.pricing.pro.point2")}</li>
              <li>{t("landing.pricing.pro.point3")}</li>
            </ul>
            <Link className="button" href="/cadastro">
              {t("landing.pricing.pro.cta")}
            </Link>
          </article>
          <article
            className="landing-price-card"
            data-reveal="up"
            style={revealDelay(2, 80)}
          >
            <span>{t("landing.pricing.network.name")}</span>
            <h3>{t("landing.pricing.network.heading")}</h3>
            <p>{t("landing.pricing.network.description")}</p>
            <ul>
              <li>{t("landing.pricing.network.point1")}</li>
              <li>{t("landing.pricing.network.point2")}</li>
              <li>{t("landing.pricing.network.point3")}</li>
            </ul>
            <Link className="button button-ghost" href="/cadastro">
              {t("landing.pricing.network.cta")}
            </Link>
          </article>
        </div>
      </section>

      <section className="landing-section landing-faq">
        <div className="landing-section-head" data-reveal="up">
          <span className="landing-eyebrow">{t("landing.faq.eyebrow")}</span>
          <h2>{t("landing.faq.title")}</h2>
        </div>
        <div className="landing-faq-grid">
          {faq.map((item, index) => (
            <details
              key={item.question}
              data-reveal="up"
              style={revealDelay(index, 55)}
            >
              <summary>{item.question}</summary>
              <p>{item.answer}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="landing-final-cta" data-reveal="scale">
        <span className="landing-eyebrow">{t("landing.cta.eyebrow")}</span>
        <h2>{t("landing.cta.title")}</h2>
        <p>{t("landing.cta.description")}</p>
        <div className="landing-hero-actions">
          <Link className="button landing-button-large" href="/cadastro">
            {t("landing.hero.createAccount")}
          </Link>
          <Link
            className="button button-ghost landing-button-large"
            href="/login"
          >
            {t("landing.cta.alreadyCustomer")}
          </Link>
        </div>
      </section>

      <footer className="landing-footer">
        <div>
          <strong>Major Studio</strong>
          <span>{t("landing.footer.tagline")}</span>
        </div>
        <div className="landing-footer-links">
          <Link href="/login">{t("landing.nav.login")}</Link>
          <Link href="/cadastro">{t("landing.footer.createAccount")}</Link>
          <a href="#recursos">{t("landing.nav.features")}</a>
          <a href="#planos">{t("landing.nav.plans")}</a>
        </div>
        <small>{t("landing.footer.copyright")}</small>
      </footer>
    </main>
  );
}
