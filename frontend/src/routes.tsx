import { createBrowserRouter, Navigate, type RouteObject } from "react-router-dom";
import MainLayout from "./layouts/MainLayout";
import { Forbidden, NotFound, ServerError } from "./pages/ErrorPage";
import { MaintenanceGuard } from "./components/MaintenanceGuard";


type Loader = () => Promise<{ default: React.ComponentType }>;
const lazyPage = (load: Loader): Pick<RouteObject, "lazy"> => ({ lazy: async () => ({ Component: (await load()).default }) });
const lazyNamed = (load: () => Promise<Record<string, React.ComponentType>>, name: string): Pick<RouteObject, "lazy"> =>
  ({ lazy: async () => ({ Component: (await load())[name] }) });


/**
 * Pages restant à construire (lots suivants) : remplacer chaque stub() par lazyPage(() => import("./pages/…")).
 * L'ordre compte : les routes statiques sont déclarées avant les routes à paramètre (:slug).
 */
export const router = createBrowserRouter([
  { path: "maintenance", ...lazyPage(() => import("./pages/Maintenance")) },
  { path: "coordination", ...lazyPage(() => import("./pages/Coordination")), errorElement: <ServerError /> },
  { path: "coordination/badges", ...lazyPage(() => import("./pages/BadgePrint")), errorElement: <ServerError /> },
  {
    
    element: <MaintenanceGuard><MainLayout /></MaintenanceGuard>,
    errorElement: <ServerError />,
    children: [
      { index: true, ...lazyPage(() => import("./pages/Home")) },
      { path: "espace-membres", ...lazyPage(() => import("./pages/MembersArea")) },
      { path: "badge/:token", ...lazyPage(() => import("./pages/Badge")) },
      { path: "jy-serai", ...lazyPage(() => import("./pages/JySerai")) },
      { path: "suivi", ...lazyNamed(() => import("./pages/Suivi"), "SuiviHome") },
      { path: "suivi/:token", ...lazyPage(() => import("./pages/Suivi")) },
      { path: "invites/:token", ...lazyPage(() => import("./pages/Invites")) },
      { path: "charte", ...lazyNamed(() => import("./pages/Charter"), "CharterOnSite") },
      { path: "charte/:token", ...lazyPage(() => import("./pages/Charter")) },
      { path: "facture/:token", ...lazyPage(() => import("./pages/InvoicePage")) },
      { path: "desinscription/:token", ...lazyPage(() => import("./pages/Unsubscribe")) },
      { path: "espace-membres/mot-de-passe", ...lazyPage(() => import("./pages/SetPassword")) },
      { path: "espace-membres/mot-de-passe-oublie", ...lazyPage(() => import("./pages/ForgotPassword")) },
      { path: "le-reseau", ...lazyPage(() => import("./pages/Network")) },
      { path: "nos-actions", ...lazyPage(() => import("./pages/OurActions")) },
      { path: "annuaire", ...lazyPage(() => import("./pages/Directory")) },
      { path: "annuaire/referencer", ...lazyPage(() => import("./pages/Referencer")) },
      { path: "annuaire/:slug", ...lazyPage(() => import("./pages/OrganizationDetail")) },
      { path: "cartographie", ...lazyPage(() => import("./pages/MapPage")) },
      { path: "evenements", ...lazyPage(() => import("./pages/Events")) },
      { path: "evenements/grand-week-end-du-pole-2026", ...lazyPage(() => import("./pages/GrandWeekEnd")) },
      { path: "evenements/:slug", ...lazyPage(() => import("./pages/EventDetail")) },
      { path: "adherer", ...lazyPage(() => import("./pages/Membership")) },
      { path: "partenaires", ...lazyPage(() => import("./pages/Partners")) },
      { path: "actualites", ...lazyPage(() => import("./pages/News")) },
      // Ancienne adresse de l'article de lancement (avant la note du 5 novembre 2026).
      { path: "actualites/urban-hub-connect-lancement-11-13-decembre-2026", element: <Navigate to="/actualites/urban-hub-connect-lancement-11-12-decembre-2026" replace /> },
      { path: "actualites/:slug", ...lazyPage(() => import("./pages/NewsDetail")) },
      { path: "presse", ...lazyPage(() => import("./pages/Press")) },
      { path: "contact", ...lazyPage(() => import("./pages/Contact")) },
      { path: "mentions-legales", ...lazyNamed(() => import("./pages/Legal"), "LegalNotice") },
      { path: "confidentialite", ...lazyNamed(() => import("./pages/Legal"), "PrivacyPolicy") },
      { path: "403", element: <Forbidden /> },
      { path: "500", element: <ServerError /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);
