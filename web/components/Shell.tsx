"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [["/", "The plan"], ["/record/", "Does it work?"], ["/simulator/", "Your battery"], ["/map/", "Europe map"], ["/how/", "How it works"]] as const;

export function Nav() {
  const path = usePathname();
  return (
    <div className="wrap bar">
      <Link className="brand" href="/">Power Market <i>Lens</i></Link>
      <nav aria-label="Pages">
        {PAGES.map(([href, name]) => (
          <Link key={href} href={href} aria-current={path.replace(/\/?$/, "/") === href ? "page" : undefined}>{name}</Link>
        ))}
      </nav>
    </div>
  );
}
