import { Link, NavLink, Outlet } from "react-router";
import gulodLogo from "src/assets/images/gulodLogo.png";

const MasterLayout = () => {
  const menus = [
    {
      name: "Dashboard",
      link: "/home",
    },
    {
      name: "Accounts",
      link: "/accounts",
    },
    {
      name: "Requests",
      link: "/requests",
    },
    {
      name: "Documents",
      link: "/documents",
    },
    {
      name: "Profile",
      link: "/profile",
    },
  ];

  return (
    <div className="h-screen">
      {/* TOPBAR */}
      <header className="topbar">
        <div className="bg-[#006b5f] px-6 h-16 flex">
          <div className="flex items-center gap-3">
            <div className="size-10">
              <img src={gulodLogo} alt="Logo" className="logo" />
            </div>
            <span className="font-bold text-white tracking-wide">
              Gulod National Highschool
            </span>
          </div>
        </div>
      </header>
      <div className="flex h-[calc(100%-64px)] bg-red-200">
        <div className="flex flex-col bg-[#ceecc9] h-[calc(100vh-64px)] p-5">
          <div className="bg-[#e9f7e7] w-fit p-4 gap-3 flex flex-col h-f rounded-md">
            {menus.map((menu) => (
              <NavLink
                to={menu.link}
                className={({ isActive }) =>
                  `rounded-md ${isActive ? "bg-[#2f9f63] text-white" : "bg-[#a9cfb3] text-[#004d41]"}`
                }
              >
                <div className=" font-semibold  w-50 text-center p-3 ">
                  {menu.name}
                </div>
              </NavLink>
            ))}
          </div>
          <div className="mt-auto text-center text-lg font-semibold text-[#004d41]">
            <Link to="/">Sign out</Link>
          </div>
        </div>
        {/* CONTENT */}
        <section className="p-6 bg-[#f6f3ea] w-full h-full overflow-y-scroll">
          <Outlet />
        </section>
      </div>
    </div>
  );
};

export default MasterLayout;
