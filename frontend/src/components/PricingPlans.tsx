import type { CreditPack, PlanId, PlanInfo } from "../api/credits";
import { useCurrency } from "../currency/CurrencyContext";
import { CurrencySelect } from "./CurrencySelect";

type Mode = "user" | "admin";

type Props = {
  plans: PlanInfo[];
  packs: CreditPack[];
  currentPlan?: PlanId | string | null;
  mode?: Mode;
  billingNote?: string;
  onSelectPlan?: (planId: PlanId) => void;
  onSelectPack?: (packId: string) => void;
  selectedPlanId?: string;
  selectedPackId?: string;
  showCurrencySelect?: boolean;
};

export function PricingPlans({
  plans,
  packs,
  currentPlan,
  mode = "user",
  billingNote,
  onSelectPlan,
  onSelectPack,
  selectedPlanId,
  selectedPackId,
  showCurrencySelect = true,
}: Props) {
  const { formatFromUsd, currency } = useCurrency();

  return (
    <div className="space-y-12">
      <section>
        <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="font-display text-2xl font-bold tracking-tight">Monthly plans</h2>
            <p className="mt-1 max-w-xl text-sm text-[var(--ink-mute)]">
              {billingNote ||
                "Credits refill every billing period. Unknown verifications are not charged."}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {showCurrencySelect ? <CurrencySelect /> : null}
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--ink-mute)]">
              {currency} · display pricing
            </p>
          </div>
        </div>

        <div className="grid gap-4 lg:grid-cols-4">
          {plans.map((plan) => {
            const active = currentPlan === plan.id;
            const selected = selectedPlanId === plan.id;
            const highlight = plan.popular || active || selected;
            return (
              <article
                key={plan.id}
                className={[
                  "relative flex flex-col border bg-[var(--bg-elevated)] p-5 transition",
                  highlight
                    ? "border-[var(--accent)] shadow-[0_0_0_1px_var(--accent)]"
                    : "border-[var(--line)] hover:border-[var(--ink-mute)]",
                ].join(" ")}
              >
                {plan.popular ? (
                  <span className="absolute -top-2.5 left-4 bg-[var(--accent)] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-[#042f2e]">
                    Most popular
                  </span>
                ) : null}
                {active ? (
                  <span className="absolute -top-2.5 right-4 bg-[var(--ink)] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-[var(--bg)]">
                    Current
                  </span>
                ) : null}

                <p className="text-sm font-bold uppercase tracking-[0.14em] text-[var(--ink-mute)]">
                  {plan.name}
                </p>
                <div className="mt-3 flex items-baseline gap-1">
                  <span className="font-display text-4xl font-bold tracking-tight">
                    {formatFromUsd(plan.price_usd)}
                  </span>
                  <span className="text-sm text-[var(--ink-mute)]">/ mo</span>
                </div>
                <p className="mt-2 text-sm font-semibold text-[var(--ink-soft)]">
                  {plan.monthly_credits.toLocaleString()} credits
                </p>
                <p className="mt-2 min-h-[40px] text-sm text-[var(--ink-mute)]">{plan.blurb}</p>

                <ul className="mt-5 flex-1 space-y-2.5 text-sm text-[var(--ink-soft)]">
                  {(plan.features || []).map((f) => (
                    <li key={f} className="flex gap-2">
                      <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--accent)]" />
                      <span>{f}</span>
                    </li>
                  ))}
                </ul>

                {mode === "admin" && onSelectPlan ? (
                  <button
                    type="button"
                    className={
                      selected
                        ? "btn-primary mt-6 w-full justify-center"
                        : "btn-secondary mt-6 w-full justify-center"
                    }
                    onClick={() => onSelectPlan(plan.id as PlanId)}
                  >
                    {selected ? "Selected" : `Assign ${plan.name}`}
                  </button>
                ) : (
                  <div className="mt-6 border-t border-[var(--line)] pt-4 text-center text-xs text-[var(--ink-mute)]">
                    {active
                      ? "This is your active plan"
                      : "Ask your provider to assign this plan"}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      </section>

      <section>
        <div className="mb-6">
          <h2 className="font-display text-2xl font-bold tracking-tight">Pay-as-you-go packs</h2>
          <p className="mt-1 max-w-xl text-sm text-[var(--ink-mute)]">
            One-time credit top-ups when you need more mid-cycle — same model as ZeroBounce /
            NeverBounce packs.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {packs.map((pack) => {
            const selected = selectedPackId === pack.id;
            return (
              <article
                key={pack.id}
                className={[
                  "border bg-[var(--bg-elevated)] p-5 transition",
                  pack.popular || selected
                    ? "border-[var(--accent)]"
                    : "border-[var(--line)] hover:border-[var(--ink-mute)]",
                ].join(" ")}
              >
                {pack.popular ? (
                  <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.16em] text-[var(--accent-dark)]">
                    Best value
                  </p>
                ) : null}
                <p className="font-semibold">{pack.name}</p>
                <p className="mt-3 font-display text-3xl font-bold">
                  {formatFromUsd(pack.price_usd)}
                </p>
                <p className="mt-1 text-sm text-[var(--ink-soft)]">
                  {pack.credits.toLocaleString()} credits
                </p>
                {pack.per_credit_usd ? (
                  <p className="mt-1 text-xs text-[var(--ink-mute)]">
                    ~{formatFromUsd(pack.per_credit_usd, { forceDecimals: 2 })} / credit
                  </p>
                ) : null}
                <p className="mt-3 text-sm text-[var(--ink-mute)]">{pack.blurb}</p>
                {mode === "admin" && onSelectPack ? (
                  <button
                    type="button"
                    className={
                      selected
                        ? "btn-primary mt-5 w-full justify-center"
                        : "btn-secondary mt-5 w-full justify-center"
                    }
                    onClick={() => onSelectPack(pack.id)}
                  >
                    {selected ? "Selected" : "Grant pack"}
                  </button>
                ) : null}
              </article>
            );
          })}
        </div>
      </section>
    </div>
  );
}
