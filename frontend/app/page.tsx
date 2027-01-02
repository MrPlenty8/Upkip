import Link from "next/link";
import { PublicHead } from "@/components/public";

const STEPS: [string, string][] = [
  ["Request", "List the items, quantities and destination."],
  ["Quote", "We price it and send you a secure link."],
  ["Approval", "Accept, ask for changes or send a purchase order."],
  ["Packing", "Our own staff pick, pack and check every package."],
  ["Dispatch", "You get the shipment details and each update."],
  ["Delivery", "Something wrong? Open a ticket on the order."],
];

export default function Home() {
  return (
    <>
      <PublicHead />
      <main>
        <section className="hero">
          <div>
            <h1>Upkip finds, buys and delivers supplies for businesses. Finish the sentence to ask for a quote.</h1>
            <form action="/request">
              <p className="sentence">
                We need <input className="qty" name="quantity" aria-label="Quantity" placeholder="12" inputMode="decimal" autoComplete="off" />{" "}
                <input className="item" name="item" aria-label="Item" placeholder="water pumps" autoComplete="off" /> delivered to{" "}
                <input className="city" name="city" aria-label="Delivery city" placeholder="city" autoComplete="off" />
              </p>
              <button>Continue the request</button>
            </form>
          </div>
        </section>
        <section className="how" aria-labelledby="how">
          <h2 id="how">What happens after you ask</h2>
          <ol className="route">
            {STEPS.map(([name, text]) => <li key={name}><strong>{name}</strong><p>{text}</p></li>)}
          </ol>
        </section>
      </main>
      <footer className="foot"><p>Quotes are free. You pay nothing on this site: an invoice follows only after you approve a quote. Already ordered? <Link href="/track">Track your order</Link>.</p></footer>
    </>
  );
}
