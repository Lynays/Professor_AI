import { lazy, Suspense, useEffect } from "react";
import { BrowserRouter, Navigate, Routes, Route, useNavigate } from "react-router-dom";
import MainLayout from "./layouts/MainLayout";
import Home from "./pages/Home";
import LectureService from "./services/lectureService";
import LibraryService from "./services/lectureLibraryService";
import WorkspaceClient from "./services/workspaceClient";

const LecturePage = lazy(() => import("./pages/LecturePage"));
const PracticePage = lazy(() => import("./pages/PracticePage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));

function WorkspaceCoordinator() {
  const navigate = useNavigate();
  useEffect(() => WorkspaceClient.start((to) => navigate(to)), [navigate]);
  return null;
}

export default function App() {
  useEffect(() => {
    void LectureService.restoreTasks();
    return LibraryService.startSync();
  }, []);
  return (
    <BrowserRouter>
      <WorkspaceCoordinator />
      <Suspense
        fallback={
          <div className="emptyState" role="status">
            正在打开课堂…
          </div>
        }
      >
        <Routes>
          <Route element={<MainLayout />}>
            <Route path="/" element={<Home />} />
            <Route path="/settings" element={<Home />} />
            <Route path="/lecture" element={<LecturePage />} />
            <Route path="/lecture/:lectureId" element={<LecturePage />} />
            <Route path="/practice" element={<PracticePage />} />
            <Route path="/profile" element={<ProfilePage />} />
          </Route>
          <Route path="*" element={<Navigate to="/lecture" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
