/** The site's own navigation and contact details: the parts of every page that are not composed. */

export const SITE_NAME = "NatyaSutra";

/** For pages that have no description of their own (most fixed pages). */
export const DEFAULT_DESCRIPTION =
  "Learn Indian classical dance and culture from celebrated gurus, wherever you are.";

export const NAV: { label: string; href: string }[] = [
  { label: "Dance classes", href: "/dance-classes" },
  { label: "Workshops", href: "/workshops" },
  { label: "Beyond Dance", href: "/beyond-dance" },
  { label: "Music", href: "/music" },
  { label: "Gurus", href: "/gurus" },
  { label: "Free lessons", href: "/free" },
];

export const FOOTER_COLUMNS: { title: string; links: { label: string; href: string }[] }[] = [
  {
    title: "Learn",
    links: [
      { label: "Dance classes", href: "/dance-classes" },
      { label: "Workshops", href: "/workshops" },
      { label: "Beyond Dance", href: "/beyond-dance" },
      { label: "Gurus", href: "/gurus" },
      { label: "Mudras", href: "/mudras" },
    ],
  },
  {
    title: "Watch and listen",
    links: [
      { label: "Free lessons", href: "/free" },
      { label: "Music", href: "/music" },
      { label: "Photo gallery", href: "/photo-gallery" },
      { label: "Video gallery", href: "/video-gallery" },
      { label: "Latest news", href: "/latest" },
    ],
  },
  {
    title: "NatyaSutra",
    links: [
      { label: "About us", href: "/about" },
      { label: "Contact", href: "/contact" },
      { label: "Shop", href: "/shop" },
    ],
  },
];

export const CONTACT = { email: "contact@natyasutra.com", phone: "+91 94464 06749", tel: "+919446406749" };

export const ABOUT_LINE =
  "NatyaSutra is an attempt to permanently preserve the rich art and cultural heritage of India, with 24/7 " +
  "online access to lessons, classes and performances of Indian art and culture.";
