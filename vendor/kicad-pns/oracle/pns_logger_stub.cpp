// Stub du logger PNS (debug dump uniquement — aucun impact sur la géométrie).
#include <router/pns_logger.h>
#include <eda_units.h>
void to_json(nlohmann::json&, const VECTOR2I&) {}
void from_json(const nlohmann::json&, VECTOR2I&) {}
namespace PNS {
ROUTER* g_oracleInstance = nullptr;
ROUTER* ROUTER::GetInstance() { return g_oracleInstance; }
void ROUTER::CommitRouting(NODE*) {}
LOGGER::LOGGER() {}
LOGGER::~LOGGER() {}
void LOGGER::Clear() {}
void LOGGER::LogM(EVENT_TYPE, const VECTOR2I&, std::vector<ITEM*>, const SIZES_SETTINGS*, int) {}
void LOGGER::Log(EVENT_TYPE, const VECTOR2I&, const ITEM*, const SIZES_SETTINGS*, int) {}
nlohmann::json LOGGER::FormatEventAsJSON(const EVENT_ENTRY&) { return nlohmann::json(); }
LOGGER::EVENT_ENTRY LOGGER::ParseEvent(const wxString&) { return EVENT_ENTRY(); }
LOGGER::EVENT_ENTRY LOGGER::ParseEventFromJSON(const nlohmann::json&) { return EVENT_ENTRY(); }
wxString LOGGER::FormatLogFileAsJSON(const LOG_DATA&) { return wxString(); }
nlohmann::json LOGGER::formatSizesAsJSON(const SIZES_SETTINGS&) { return nlohmann::json(); }
nlohmann::json LOGGER::formatRouterItemAsJSON(const PNS::ITEM*) { return nlohmann::json(); }
nlohmann::json LOGGER::formatShapeAsJSON(const SHAPE*) { return nlohmann::json(); }
SIZES_SETTINGS LOGGER::parseSizesFromJSON(const nlohmann::json&) { return SIZES_SETTINGS(); }
}

#include <base_units.h>
const PCB_IU_SCALE pcbIUScale{};
const EDA_IU_SCALE edaIUScale{};
