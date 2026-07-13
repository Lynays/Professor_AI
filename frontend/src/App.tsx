import { BrowserRouter, Routes, Route } from "react-router-dom";

import Home from "./pages/Home";
import LecturePage from "./pages/LecturePage";
import PracticePage from "./pages/PracticePage";
import ProfilePage from "./pages/ProfilePage";

export default function App() {

    return (

        <BrowserRouter>

            <Routes>

                <Route

                    path="/"

                    element={<Home />}

                />

                <Route

                    path="/lecture"

                    element={<LecturePage />}

                />

                <Route

                    path="/practice"

                    element={<PracticePage />}

                />

                <Route

                    path="/profile"

                    element={<ProfilePage />}

                />

            </Routes>

        </BrowserRouter>

    );

}