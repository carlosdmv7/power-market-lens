import { Nav } from "./Shell";

/** The petrol band with the page's answer, then its content. */
export function Page({ hero, children }: { hero: React.ReactNode; children: React.ReactNode }) {
  return (
    <>
      <header className="band"><Nav /><div className="wrap hero">{hero}</div></header>
      <main id="content" className="wrap">{children}</main>
    </>
  );
}
