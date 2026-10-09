import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Routes, Route } from "react-router-dom";
import Home from "./pages/Home";
const LecturePage = lazy(() => import("./pages/LecturePage"));
const PracticePage = lazy(() => import("./pages/PracticePage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
export default function App() {
  return (
    <BrowserRouter>
      <Suspense
        fallback={
          <div className="emptyState" role="status">
            正在打开课堂…
          </div>
        }
      >
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/lecture" element={<LecturePage />} />
          <Route path="/practice" element={<PracticePage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="*" element={<Navigate to="/lecture" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
