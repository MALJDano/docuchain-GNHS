import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { useState } from "react";
import {
  LayoutDashboard,
  Users,
  ClipboardList,
  FileText,
  UserCircle,
  LogOut,
  ChevronRight,
  Menu,
  Cpu,
  PanelsTopLeft,
} from "lucide-react";

import gulodLogo from "src/assets/images/gulodLogo.png";
import { Separator } from "@/shared/components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/shared/components/ui/sheet";
import { Button } from "@/shared/components/ui/button";
import { useLogout, useMe } from "@/features/account-management/hooks/useAuth";

const menus = [
  {
    name: "Dashboard",
    link: "/admin/home",
    icon: LayoutDashboard,
  },
  {
    name: "Accounts",
    link: "/admin/accounts",
    icon: Users,
    adminOnly: true,
  },
  {
    name: "Requests",
    link: "/admin/requests",
    icon: ClipboardList,
  },
  {
    name: "Documents",
    link: "/admin/documents",
    icon: FileText,
  },
  {
    name: "AI Model Lab",
    link: "/admin/model-lab",
    icon: Cpu,
  },
  {
    name: "Profile",
    link: "/admin/profile",
    icon: UserCircle,
  },
  {
    name: "Landing Page",
    link: "/admin/landing-page",
    icon: PanelsTopLeft,
    adminOnly: true,
  },
];

const Navigation = ({ onNavigate }) => {
  const { data: user } = useMe();
  return (
    <nav className="space-y-1 w-full">
      {menus
        .filter((menu) => !menu.adminOnly || user?.role === "Admin")
        .map((menu) => {
          const Icon = menu.icon;

          return (
            <NavLink
              key={menu.link}
              to={menu.link}
              onClick={onNavigate}
              className={({ isActive }) =>
                `group flex items-center gap-3 px-3 py-3 rounded-lg transition-all duration-200 w-full ${
                  isActive
                    ? "bg-[#2f9f63] text-white shadow-sm"
                    : "text-[#285c4b] hover:bg-[#e9f7e7] hover:text-[#006b5f]"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    size={20}
                    strokeWidth={isActive ? 2.5 : 2}
                    className={
                      isActive
                        ? "text-white"
                        : "text-[#4f8064] group-hover:text-[#006b5f]"
                    }
                  />

                  <span className="font-semibold flex-1">{menu.name}</span>

                  {isActive && (
                    <ChevronRight size={17} className="text-white/80" />
                  )}
                </>
              )}
            </NavLink>
          );
        })}
    </nav>
  );
};

const SidebarContent = ({ onNavigate }) => {
  const { mutate: logout } = useLogout();
  const navigate = useNavigate();

  return (
    <div className="flex flex-col h-full w-full">
      {/* Navigation */}
      <div className="flex-1 overflow-y-auto w-full">
        <div className="px-3 mb-3">
          <p className="text-xs font-bold uppercase tracking-wider text-[#52745e]">
            Navigation
          </p>
        </div>

        <Navigation onNavigate={onNavigate} />
      </div>

      {/* Footer */}
      <div className="pt-4">
        <Separator className="mb-4 bg-[#afd3aa]" />

        <Button
          onClick={() => {
            logout(undefined, {
              onSettled: () => navigate("/admin/login", { replace: true }),
            });
          }}
          variant="ghost"
          className="group w-full flex items-center justify-start gap-3 px-3 py-3 rounded-lg text-[#285c4b] hover:bg-[#e9f7e7] hover:text-red-600 transition-all duration-200"
        >
          <LogOut
            size={20}
            className="text-[#52745e] group-hover:text-red-500"
          />

          <span className="font-semibold">Sign out</span>
        </Button>
      </div>
    </div>
  );
};

const MasterLayout = () => {
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="h-screen overflow-hidden bg-[#f6f3ea]">
      {/* TOPBAR */}
      <header className="h-16 bg-[#006b5f] shadow-md relative z-40">
        <div className="h-full px-4 md:px-6 flex items-center justify-between">
          {/* Logo */}
          <Link
            to="/admin/home"
            className="flex items-center gap-3 min-w-0"
            aria-label="Go to home"
          >
            <div className="size-10 shrink-0 rounded-lg bg-white/10 p-1.5 flex items-center justify-center">
              <img
                src={gulodLogo}
                alt="Gulod National Highschool Logo"
                className="w-full h-full object-contain"
              />
            </div>

            <span className="font-bold text-white tracking-wide leading-tight truncate">
              Gulod National Highschool
            </span>
          </Link>

          {/* MOBILE MENU */}
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger
              render={
                <Button
                  variant="ghost"
                  size="icon"
                  className="lg:hidden text-white hover:bg-white/10 hover:text-white"
                />
              }
            >
              <Menu size={24} />
              <span className="sr-only">Open navigation menu</span>
            </SheetTrigger>

            <SheetContent
              side="left"
              className="w-72 bg-[#ceecc9] border-[#b7dcb2] p-4"
            >
              <SheetHeader className="mb-5">
                <SheetTitle className="flex items-center gap-3 text-[#285c4b]">
                  <Link
                    to="/admin/home"
                    className="flex items-center gap-3"
                    aria-label="Go to home"
                  >
                    <div className="size-9 rounded-lg bg-white/50 p-1.5 flex items-center justify-center">
                      <img
                        src={gulodLogo}
                        alt=""
                        className="w-full h-full object-contain"
                      />
                    </div>

                    <span className="text-sm font-bold">
                      Gulod National Highschool
                    </span>
                  </Link>
                </SheetTitle>
              </SheetHeader>

              <SidebarContent onNavigate={() => setMenuOpen(false)} />
            </SheetContent>
          </Sheet>
        </div>
      </header>

      {/* BODY */}
      <div className="flex h-[calc(100vh-64px)]">
        {/* DESKTOP SIDEBAR */}
        <aside className="hidden lg:flex w-64 shrink-0 bg-[#ceecc9] border-r border-[#b7dcb2] p-4">
          <SidebarContent />
        </aside>

        {/* CONTENT */}
        <main className="flex-1 min-w-0 p-4 md:p-6 bg-[#f6f3ea] overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
};

export default MasterLayout;
