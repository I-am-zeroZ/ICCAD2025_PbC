#include "Database.h"

#include "BsRouteInfo.h"
#include "Cell.h"
#include "DatabaseClass.h"
#include "DesignRule.h"
#include "GCellGrid.h"
#include "Geometry.h"
#include "Layer.h"
#include "Net.h"
#include "Pin.h"
#include "Region.h"
#include "Row.h"
#include "SNet.h"
#include "Site.h"
#include "SiteMap.h"
#include "Via.h"
#include "common/lib/Liberty.h"
#include "common/utils/utils.h"
#include <limits>
#include <algorithm>
#include <string>

#include <omp.h>

using namespace db;

string validate_token(string& name) {
    // remove '\'
    string::size_type pos = 0;
    while ((pos = name.find('\\', pos)) != string::npos) {
        name.erase(pos, 1);
    }
    // remove ' '
    pos = 0;
    while ((pos = name.find(' ', pos)) != string::npos) {
        name.erase(pos, 1);
    }
    return name;
}

/***** Database *****/
Database::Database() {
    clear();
    _buffer = new char[_bufferCapacity];
    powerNet = new PowerNet();
    siteMap = new SiteMap();
    gcellgrid = new GCellGrid();
    bsRouteInfo = new BsRouteInfo();
    edgetypes = new EdgeTypes();
}

Database::~Database() {
    delete[] _buffer;
    _buffer = nullptr;
    clear();
    // for regions.push_back(new Region("default"));
    CLEAR_POINTER_LIST(regions);
    logger.info("destruct rawdb");
}

void Database::load() {
    // ----- design related options -----

    if (setting.BookshelfAux != "") {
        setting.Format = "bookshelf";
        readBSAux(setting.BookshelfAux, setting.BookshelfPl);
        def_read = true;
    }

    if (setting.LefFile != "") {
        setting.Format = "lefdef";
        readLEF(setting.LefFile);
        lef_read = true;
    } else if ((setting.LefCell != "") && (setting.LefTech != "")) {
        setting.Format = "lefdef";
        readLEF(setting.LefTech);
        readLEF(setting.LefCell);
        lef_read = true;
    } else if (setting.LefFiles.size() > 0) {
        setting.Format = "lefdef";
        for (auto lef : setting.LefFiles) {
            readLEF(lef);
        }
        lef_read = true;
    }

    if (setting.CellLib != "") {
        auto lib = std::make_shared<gt::CellLib>();
        if (lef_read) {
            lib->rawdb = this;
        }
        lib->read(setting.CellLib);
        lib->finish_read();
        // lib->write_cell_types_csv("cell_types.csv");
        cell_libs_[gt::MIN] = lib;
        cell_libs_[gt::MAX] = cell_libs_[gt::MIN];
        liberty_read = true;
    } else if (setting.CellLib_MIN != "" && setting.CellLib_MAX != "") {
        auto lib_min = std::make_shared<gt::CellLib>();
        auto lib_max = std::make_shared<gt::CellLib>();
        if (lef_read) {
            lib_min->rawdb = this;
            lib_max->rawdb = this;
        }
        lib_min->read(setting.CellLib_MIN);
        lib_max->read(setting.CellLib_MAX);
        lib_min->finish_read();
        lib_max->finish_read();
        // lib_min->write_cell_types_csv("cell_types_min.csv");
        // lib_max->write_cell_types_csv("cell_types_max.csv");        
        cell_libs_[gt::MIN] = lib_min;
        cell_libs_[gt::MAX] = lib_max;
        liberty_read = true;
    }  else if (setting.LibFiles.size() > 0) {
        auto lib = std::make_shared<gt::CellLib>();
        if (lef_read) lib->rawdb = this;
        #pragma omp parallel for num_threads(setting.numThreads) schedule(dynamic) 
        for (int i = 0; i < setting.LibFiles.size(); i++) {
            lib->read(setting.LibFiles[i]);
        }
        lib->finish_read();
        // lib->write_cell_types_csv("cell_types.csv");
        cell_libs_[gt::MIN] = lib;
        cell_libs_[gt::MAX] = cell_libs_[gt::MIN];
        liberty_read = true;
    }


    if (setting.DefFile != "") {
        setting.Format = "lefdef";
        readDEF(setting.DefFile);
        readDEFPG(setting.DefFile);
        def_read = true;
    }

    
    for (auto &single_cell : name_cells) {
        // get first string before _
        auto cell_base_type = get_cell_base_type(single_cell.second->ctype()->name);
        string cell_base_name = std::get<0>(cell_base_type) + std::get<1>(cell_base_type);
        auto &cell_sizes = cell_libs_[gt::MIN]->lib_cells_base_type2sizes_[cell_base_name];
        // Sort cell sizes from small to large based on numeric multiplier
        std::sort(cell_sizes.begin(), cell_sizes.end(), [&](const string& a, const string& b) {
            // Extract size multiplier from cell names (e.g., "x2", "x4", "x10")
            auto get_size_multiplier = [](const string& cell_name) -> double {
                size_t pos_x = cell_name.find('x');
                size_t pos_p = cell_name.find('p');
                if (pos_x == string::npos) {
                    // Debug: log cell names that don't have 'x'
                    logger.debug("Cell name without 'x': %s", cell_name.c_str());
                    return 0;
                }
                
                size_t pos_under = cell_name.find('_', pos_x + 1);
                if (pos_under == string::npos) {
                    // Debug: log cell names that don't have '_' after 'x'
                    logger.debug("Cell name without '_' after 'x': %s", cell_name.c_str());
                    return 0;
                }
                
                string size_part = cell_name.substr(pos_x + 1, pos_under - pos_x - 1);

                // 'p' symbolizes the decimal point
                if(pos_p != string::npos)
                {
                    string int_part = size_part.substr(0, pos_p - pos_x - 1);
                    size_part = (int_part.empty() ? "0" : int_part) + "." + size_part.substr(pos_p - pos_x);
                }
                
                // Handle "f" suffix (fast variant) - treat as decimal
                if (size_part.back() == 'f') {
                    size_part.pop_back();
                }
                
                // Safe string to int conversion with error handling
                try {
                    if (size_part.empty()) {
                        logger.debug("Empty size part for cell: %s", cell_name.c_str());
                        return 0;
                    }
                    
                    // Check if the string contains only digits
                    // if (size_part.find_first_not_of("0123456789") != string::npos) {
                    //     logger.debug("Non-numeric size part '%s' for cell: %s", size_part.c_str(), cell_name.c_str());
                    //     return 0; // Return 0 for non-numeric strings
                    // }
                    
                    double result = std::stod(size_part);
                    return result;
                } catch (const std::exception& e) {
                    logger.debug("Exception converting size part '%s' for cell: %s - %s", size_part.c_str(), cell_name.c_str(), e.what());
                    return 0.0; // Return 0 for any conversion errors
                }
            };
            
            double size_a = get_size_multiplier(a);
            double size_b = get_size_multiplier(b);
            
            // If both have the same numeric size, sort alphabetically to maintain consistent ordering
            if (fabs(size_a - size_b) < 1e-6) {
                return a < b;
            }
            
            return size_a < size_b;
        });
    }

        

    if (setting.Size != "") {
        readSize(setting.Size);
    }

    if (setting.Constraints != "") {
        readConstraints(setting.Constraints);
    }

    // verilog is unused now
    if (setting.Verilog != "") {
        readVerilog_yy(setting.Verilog);
    }

    

    logger.info("Finish loading rawdb");
}

void Database::reset() {
    delete[] _buffer;
    _buffer = nullptr;
    clear();
    _buffer = new char[_bufferCapacity];
    name_celltypes.clear();
    name_cells.clear();
    name_nets.clear();
    name_iopins.clear();
    name_viatypes.clear();

    layers.clear();

    routeBlockages.clear();
    placeBlockages.clear();

    powerNet = new PowerNet();
    siteMap = new SiteMap();
    gcellgrid = new GCellGrid();
    bsRouteInfo = new BsRouteInfo();
    edgetypes = new EdgeTypes();
    dbIssues.clear();

    dieLX = 0;
    dieLY = 0;
    dieHX = 0;
    dieHY = 0;

    coreLX = 0;
    coreLY = 0;
    coreHX = 0;
    coreHY = 0;

    siteW = 0;
    siteH = 0;
    nSitesX = 0;
    nSitesY = 0;

    maxDensity = 0;
    maxDisp = 0;
}

void Database::clear() {
    clearDesign();
    clearLibrary();
    clearTechnology();
}

void Database::clearTechnology() {
    CLEAR_POINTER_LIST(viatypes);
    CLEAR_POINTER_MAP(ndrs);
}

void Database::clearLibrary() {
    CLEAR_POINTER_LIST(lefsites);
    CLEAR_POINTER_LIST(celltypes);
}

void Database::clearDesign() {
    CLEAR_POINTER_LIST(cells);
    CLEAR_POINTER_LIST(iopins);
    CLEAR_POINTER_LIST(nets);
    CLEAR_POINTER_LIST(rows);
    CLEAR_POINTER_LIST(regions);
    CLEAR_POINTER_LIST(snets);
    CLEAR_POINTER_LIST(tracks);

    DBU_Micron = -1.0;
    designName = "";
    regions.push_back(new Region("default"));

    if (!powerNet) {
        delete powerNet;
    }
    if (!siteMap) {
        delete siteMap;
    }
    if (!gcellgrid) {
        delete gcellgrid;
    }
    if (!bsRouteInfo) {
        delete bsRouteInfo;
    }
    if (!edgetypes) {
        delete edgetypes;
    }
}

void Database::save(const std::string_view given_prefix, const std::string_view format, bool inplace_changes) {
    std::string filename;
    std::string_view format_write(setting.Format);
    if (format != "") {
        if (format == "bookshelf" || format == "lefdef") {
            format_write = format;
        } else {
            std::cout << "[Warning] Cannot save placement! filename: " << filename << " format: " << setting.Format
                  << std::endl;
            std::cout << "[Warning] Use default format: " << setting.Format << std::endl;
        }
    }
    
    if (given_prefix != "") {
        filename = given_prefix;
        if (format_write == "bookshelf") {
            filename += ".pl";
        } else if (format_write == "lefdef") {
            filename += ".def";
        }
    } else {
        filename = setting.OutputFile;
    }
    // std::cout << "filename: " << filename << std::endl;
    // std::cout << "format_write: " << format_write << std::endl;
    // std::cout << "format: " << format << std::endl;
    if (format_write == "bookshelf" && filename != "") {
        if (setting.Format == "lefdef" && format_write == "bookshelf") {
            logger.warning("Convert placement from lefdef to bookshelf format with siteW = 1.");
            std::cout << "Convert placement from lefdefto bookshelf format with siteW = 1." << std::endl;
            writeBSPl(filename, 1);
        } else {
            writeBSPl(filename);
        }
    } else if (format_write == "lefdef" && filename != "") {
        writeICCAD2017(setting.DefFile, filename, inplace_changes);
    } else {
        std::cout << "[Error] Cannot save placement! filename: " << filename << " format: " << setting.Format
                  << std::endl;
    }
}

bool Database::placed() {
    for (Cell* cell : cells) {
        if (!cell->placed()) {
            return false;
        }
    }
    return true;
}

bool Database::detailedRouted() {
    for (Net* net : nets) {
        if (!net->detailedRouted()) {
            return false;
        }
    }
    return true;
}

bool Database::globalRouted() {
    for (Net* net : nets) {
        if (!net->globalRouted()) {
            return false;
        }
    }
    return true;
}

void Database::SetupLayers() {
#ifndef NDEBUG
    int maxRLayer = 0;
    int maxCLayer = 0;
    for (const Layer& layer : layers) {
        if (layer.isRouteLayer()) {
            assert(layer.rIndex == maxRLayer++);
        } else if (layer.isCutLayer()) {
            assert(layer.cIndex == maxCLayer++);
        }
    }
#endif
}

void Database::SetupCellLibrary() {
    for (auto celltype : celltypes) {
        if (!celltype->stdcell) {
            continue;
        }
        for (const PinType* pin : celltype->pins) {
            if (pin->type() != 'p' && pin->type() != 'g') {
                continue;
            }
            for (const Geometry& shape : pin->shapes) {
                if (shape.ly < 0 && shape.hy > 0) {
                    celltype->_botPower = pin->type();
                }
                if (shape.ly < celltype->height && shape.hy > celltype->height) {
                    celltype->_topPower = pin->type();
                }
            }
            if (celltype->_botPower != 'x' && celltype->_topPower != 'x') {
                break;
            }
        }
    }
}

/*
site height as the smallest row height
site width as the smallest step x in rows
*/
void Database::SetupFloorplan() {
    coreLX = INT_MAX;
    coreHX = INT_MIN;
    coreLY = INT_MAX;
    coreHY = INT_MIN;
    siteW = INT_MAX;
    siteH = INT_MAX;

    std::sort(rows.begin(), rows.end(), [](const Row* a, const Row* b) {
        return (a->y() == b->y()) ? (a->x() < b->x()) : (a->y() < b->y());
    });

    for (CellType* celltype : celltypes) {
        if (!celltype->stdcell) {
            continue;
        }
        siteH = std::min(siteH, celltype->height);
    }

    for (Row* row : rows) {
        siteW = std::min(siteW, row->xStep());
        coreLX = std::min(row->x(), coreLX);
        coreLY = std::min(row->y(), coreLY);
        coreHX = std::max(row->x() + (int)row->width(), coreHX);
        coreHY = std::max(row->y() + siteH, coreHY);
    }

    for (Site* lefsite : lefsites) {
        if (lefsite->siteClassName() == "CORE") {
            if (siteW != (unsigned)lefsite->width()) {
                logger.warning("siteW %d in DEF is inconsistent with siteW %d in LEF.",
                               static_cast<int>(siteW),
                               static_cast<int>(lefsite->width()));
            }
            if (siteH != lefsite->height()) {
                logger.warning("siteH %d in DEF is inconsistent with siteH %d in LEF.",
                               static_cast<int>(siteH),
                               static_cast<int>(lefsite->height()));
            }
            break;
        }
    }

    nSitesX = (coreHX - coreLX) / siteW;
    nSitesY = (coreHY - coreLY) / siteH;
    if (!maxDisp) {
        maxDisp = nSitesX;
    }
}

void Database::SetupRegions() {
    // setup default region
    regions[0]->addRect(coreLX, coreLY, coreHX, coreHY);

    if (!setting.EnableFence) {
        for (size_t i = 1; i < regions.size(); ++i) {
            delete regions[i];
        }
        regions.resize(1);
    }

    unsigned numRegions = regions.size();
    // setup region members
    // convert rect to horizontal slices
    for (unsigned char i = 0; i != numRegions; ++i) {
        regions[i]->id = i;
        regions[i]->resetRects();
    }
    // associate cells to regions according to cell name
    for (Region* region : regions) {
        //	each member group name
        for (string member : region->members) {
            if (member[member.length() - 1] == '*') {
                // member group name involve wildcard
                member = member.substr(0, member.length() - 1);
                for (Cell* cell : cells) {
                    if (cell->name().substr(0, member.length()) == member) {
                        cell->region = region;
                    }
                }
            } else {
                // member group name is a particular cell name
                Cell* cell = getCell(member);
                if (!cell) {
                    logger.error("cell name (%s) not found for group (%s)", member.c_str(), region->name().c_str());
                }
                cell->region = region;
            }
        }
    }
    // associate remaining cells to default region
    for (Cell* cell : cells) {
        if (!cell->region) {
            cell->region = regions[0];
        }
    }
}

void Database::SetupSiteMap() {
    // set up site map
    siteMap->siteL = coreLX;
    siteMap->siteR = coreHX;
    siteMap->siteB = coreLY;
    siteMap->siteT = coreHY;
    siteMap->siteStepX = siteW;
    siteMap->siteStepY = siteH;
    siteMap->siteNX = nSitesX;
    siteMap->siteNY = nSitesY;
    siteMap->initSiteMap(nSitesX, nSitesY);

    // mark site partially overlapped by fence
    int nRegions = regions.size();
    for (int i = 1; i < nRegions; i++) {
        // skipped the default region
        Region* region = regions[i];

        logger.verbose("region : %s", region->name().c_str());
        // partially overlap at left/right
        vector<Rectangle> hSlices = region->rects;
        Rectangle::sliceH(hSlices);
        for (int j = 0; j < (int)hSlices.size(); j++) {
            int lx = hSlices[j].lx;
            int hx = hSlices[j].hx;
            int olx = binOverlappedL(lx, siteMap->siteL, siteMap->siteR, siteMap->siteStepX);
            int ohx = binOverlappedR(hx, siteMap->siteL, siteMap->siteR, siteMap->siteStepX);
            int clx = binContainedL(lx, siteMap->siteL, siteMap->siteR, siteMap->siteStepX);
            int chx = binContainedR(hx, siteMap->siteL, siteMap->siteR, siteMap->siteStepX);
            int sly = binOverlappedL(hSlices[j].ly, siteMap->siteB, siteMap->siteT, siteMap->siteStepY);
            int shy = binOverlappedR(hSlices[j].hy, siteMap->siteB, siteMap->siteT, siteMap->siteStepY);
            if (olx != clx) {
                for (int y = sly; y <= shy; y++) {
                    siteMap->blockRegion(olx, y);
                }
            }
            if (ohx != chx) {
                for (int y = sly; y <= shy; y++) {
                    siteMap->blockRegion(ohx, y);
                }
            }
        }
        //  partially overlap at bottom/top
        vector<Rectangle> vSlices = region->rects;
        Rectangle::sliceV(vSlices);
        for (const Rectangle& vSlice : vSlices) {
            int ly = vSlice.ly;
            int hy = vSlice.hy;
            const unsigned oly = binOverlappedL(ly, siteMap->siteB, siteMap->siteT, siteMap->siteStepY);
            const unsigned ohy = binOverlappedR(hy, siteMap->siteB, siteMap->siteT, siteMap->siteStepY);
            const int cly = binContainedL(ly, siteMap->siteB, siteMap->siteT, siteMap->siteStepY);
            const int chy = binContainedR(hy, siteMap->siteB, siteMap->siteT, siteMap->siteStepY);
            const unsigned slx = binOverlappedL(vSlice.lx, siteMap->siteL, siteMap->siteR, siteMap->siteStepX);
            const unsigned shx = binOverlappedR(vSlice.hx, siteMap->siteL, siteMap->siteR, siteMap->siteStepX);
            if ((int)oly != cly) {
                for (unsigned x = slx; x <= shx; ++x) {
                    siteMap->blockRegion(x, oly);
                }
            }
            if ((int)ohy != chy) {
                for (unsigned x = slx; x <= shx; ++x) {
                    siteMap->blockRegion(x, ohy);
                }
            }
        }

        for (const Rectangle& rect : hSlices) {
            siteMap->setRegion(rect.lx, rect.ly, rect.hx, rect.hy, region->id);
        }
        for (const Rectangle& rect : vSlices) {
            siteMap->setRegion(rect.lx, rect.ly, rect.hx, rect.hy, region->id);
        }
    }

    // mark all sites blocked
    siteMap->setSites(coreLX, coreLY, coreHX, coreHY, SiteMap::SiteBlocked);

    // mark rows as non-blocked
    for (const Row* row : rows) {
        int lx = row->x();
        int ly = row->y();
        int hx = row->x() + row->width();
        int hy = row->y() + siteH;
        siteMap->unsetSites(lx, ly, hx, hy, SiteMap::SiteBlocked);
    }

    // mark blocked sites
    for (const Cell* cell : cells) {
        if (!cell->fixed()) {
            continue;
        }
        int lx = cell->lx();
        int ly = cell->ly();
        int hx = cell->hx();
        int hy = cell->hy();

        siteMap->setSites(lx, ly, hx, hy, SiteMap::SiteBlocked);
        siteMap->blockRegion(lx, ly, hx, hy);
    }

    for (const Rectangle& placeBlockage : placeBlockages) {
        int lx = placeBlockage.lx;
        int ly = placeBlockage.ly;
        int hx = placeBlockage.hx;
        int hy = placeBlockage.hy;
        siteMap->setSites(lx, ly, hx, hy, SiteMap::SiteBlocked);
        siteMap->blockRegion(lx, ly, hx, hy);
    }

    for (const SNet* snet : snets) {
        for (const Geometry& geo : snet->shapes) {
            switch (geo.layer.rIndex) {
                case 1:
                    if (geo.layer.direction == 'v') {
                        siteMap->setSites(geo.lx, geo.ly, geo.hx, geo.hy, SiteMap::SiteM2Blocked);
                    }
                    break;
                case 2:
                    siteMap->setSites(geo.lx, geo.ly, geo.hx, geo.hy, SiteMap::SiteM3Blocked);
                    break;
                default:
                    break;
            }
        }
    }

    for (const db::IOPin* iopin : iopins) {
        for (const Geometry& shape : iopin->type->shapes) {
            switch (shape.layer.rIndex) {
                case 0:
                    break;
                case 1:
                    siteMap->setSites(shape.lx + iopin->x,
                                      shape.ly + iopin->y,
                                      shape.hx + iopin->x,
                                      shape.hy + iopin->y,
                                      SiteMap::SiteM2BlockedIOPin);
                    break;
                case 2:
                    break;
                default:
                    break;
            }
        }
    }

    siteMap->nSites = siteMap->siteNX * siteMap->siteNY;
    siteMap->nPlaceable = 0;
    siteMap->nRegionSites.resize(regions.size(), 0);
    for (int y = 0; y < siteMap->siteNY; y++) {
        for (int x = 0; x < siteMap->siteNX; x++) {
            if (siteMap->getSiteMap(x, y, SiteMap::SiteBlocked) || siteMap->getSiteMap(x, y, SiteMap::SiteM2Blocked) ||
                siteMap->getSiteMap(x, y, SiteMap::SiteM2BlockedIOPin)) {
                continue;
            }
            siteMap->nPlaceable++;
            unsigned char region = siteMap->getRegion(x, y);
            if (region != Region::InvalidRegion) {
                siteMap->nRegionSites[region]++;
            }
        }
    }

    logger.verbose("core area: %ld", siteMap->nSites);
    logger.verbose(
        "placeable: %ld (%lf%%)", siteMap->nPlaceable, (double)siteMap->nPlaceable / (double)siteMap->nSites * 100.0);
    for (int i = 0; i < (int)regions.size(); i++) {
        logger.verbose("region %d : %ld (%lf%%)",
                       i,
                       siteMap->nRegionSites[i],
                       (double)siteMap->nRegionSites[i] / (double)siteMap->nPlaceable);
    }
}

void Database::SetupRows() {
    // verify row flipping conflict
    bool flipCheckPass = true;
    std::vector<char> flip(nSitesY, 0);
    std::vector<int> orients(nSitesY, -1);
    for (Row* row : rows) {
        char isFlip = (row->flip() ? 1 : 2);
        int y = (row->y() - coreLY) / siteH;
        orients[y] = row->orient();  // TODO: how to handle multiple ROW
                                     // definitions on same y?
        if (flip[y] == 0) {
            flip[y] = isFlip;
        } else if (flip[y] != isFlip) {
            logger.error("row flip conflict %d : %d", y, isFlip);
            flipCheckPass = false;
        }
    }

    if (!flipCheckPass) {
        logger.error("row flip checking fail");
    }

    if (rows.size() != nSitesY) {
        logger.error("resize rows %d->%d", (int)rows.size(), nSitesY);
        for (Row*& row : rows) {
            delete row;
            row = nullptr;
        }
    }
    rows.resize(nSitesY, nullptr);

    // NOTE: currently we only support one step size
    const int stepX = (coreHX - coreLX) / nSitesX;
    // NOTE: currently we only support horizontal row

    for (unsigned y = 0; y != nSitesY; ++y) {
        rows[y] = new Row("core_SITE_ROW_" + std::to_string(y), "core", coreLX, coreLY + y * siteH);
        rows[y]->xStep(stepX);
        rows[y]->yStep(0);
        rows[y]->xNum(nSitesX);
        rows[y]->yNum(1);
        rows[y]->flip(flip[y] == 1);
        rows[y]->orient(orients[y]);
    }

    // set row power-rail
    bool topNormal = true;
    bool botNormal = true;
    bool shrNormal = true;
    for (unsigned y = 0; y < nSitesY; y++) {
        Row* row = rows[y];
        int ly = row->y();
        int hy = row->y() + siteH;
        if (!powerNet->getRowPower(ly, hy, row->_topPower, row->_botPower)) {
            if (topNormal && row->topPower() == 'x') {
                if (y + 1 == nSitesY) {
                    logger.warning(
                        "Top power rail of the row at y=%d is not connected to "
                        "power rail",
                        row->y());
                } else {
                    logger.error(
                        "Top power rail of the row at y=%d is not connected to "
                        "power rail",
                        row->y());
                    topNormal = false;
                }
            }
            if (botNormal && row->botPower() == 'x') {
                if (y) {
                    logger.error(
                        "Bottom power rail of the row at y=%d is not connected "
                        "to power rail",
                        row->y());
                    botNormal = false;
                } else {
                    logger.warning(
                        "Bottom power rail of the row at y=%d is not connected "
                        "to power rail",
                        row->y());
                }
            }
        }
        if (shrNormal && row->topPower() == row->botPower()) {
            logger.error(
                "Top and Bottom power rail of the row at y=%d share the same "
                "power %c",
                row->y(),
                row->topPower());
            shrNormal = false;
        }
    }
}

void Database::SetupRowSegments() {
    for (Row* row : rows) {
        int xL = row->getSiteL(this->coreLX, this->siteW);
        int xR = row->getSiteR(this->coreLX, this->siteW);
        int y = row->getSiteB(this->coreLY, this->siteH);
        RowSegment segment;
        bool b1 = true;
        bool b2 = true;
        Region* r1 = NULL;
        Region* r2 = NULL;
        for (int x = xL; x <= xR; x++) {
            if (x == xR) {
                b2 = true;
                r2 = NULL;
            } else {
                b2 = siteMap->getSiteMap(x, y, SiteMap::SiteBlocked);
                if (setting.EnablePG) {
                    b2 = b2 || siteMap->getSiteMap(x, y, SiteMap::SiteM2Blocked);
                }
                if (setting.EnableIOPin) {
                    b2 = b2 || siteMap->getSiteMap(x, y, SiteMap::SiteM2BlockedIOPin);
                }
                if (setting.EnableFence) {
                    r2 = getRegion(siteMap->getRegion(x, y));
                } else {
                    r2 = regions[0];
                }
            }
            if ((b1 || !r1) && !b2) {
                segment.x = coreLX + x * siteW;
                segment.w = siteW;
                segment.region = r2;
            } else if (!b1 && r1 && (b2 || !r2)) {
                row->segments.push_back(segment);
            } else if (!b1 && !b2 && (r1 == r2)) {
                segment.w += siteW;
            } else if (!b1 && !b2 && (r1 != r2)) {
                row->segments.push_back(segment);
                segment.x = coreLX + x * siteW;
                segment.w = siteW;
                segment.region = r2;
            }
            b1 = b2;
            r1 = r2;
        }
    }
}

void Database::setup() {
    if (def_read) {
        SetupLayers();
        SetupFloorplan();
    }
    SetupCellLibrary();
    SetupRegions();
    if (!setting.liteMode) {
        SetupSiteMap();
        SetupRows();
        SetupRowSegments();
    }
    logger.info("Finish setting up rawdb");
}

Layer& Database::addLayer(const string& name, const char type) {
    layers.emplace_back(name, type);
    Layer& newlayer = layers.back();
    name_layers.emplace(name, &newlayer);
    if (layers.size() == 1) {
        if (type == 'r') {
            newlayer.rIndex = 0;
        }
    } else {
        Layer& oldlayer = layers[layers.size() - 2];
        oldlayer._above = &newlayer;
        newlayer._below = &oldlayer;
        if (type == 'r') {
            newlayer.rIndex = oldlayer.cIndex + 1;
        } else {
            newlayer.cIndex = oldlayer.rIndex;
        }
    }
    return newlayer;
}

Site* Database::addSite(const string& name, const string& siteClassName, const int w, const int h) {
    for (unsigned i = 0; i < lefsites.size(); i++) {
        if (name == lefsites[i]->name()) {
            logger.warning("site re-defined: %s", name.c_str());
            return lefsites[i];
        }
    }
    Site* site = new Site(name, siteClassName, w, h);
    lefsites.push_back(site);
    return site;
}

ViaType* Database::addViaType(const string& name, bool isDef) {
    ViaType* viatype = getViaType(name);
    if (viatype) {
        logger.warning("via type re-defined: %s", name.c_str());
        return viatype;
    }
    viatype = new ViaType(name, isDef);
    name_viatypes[name] = viatype;
    viatypes.push_back(viatype);
    return viatype;
}

CellType* Database::addCellType(const string& name, unsigned libcell) {
    CellType* celltype = getCellType(name);
    if (celltype) {
        logger.warning("cell type re-defined: %s", name.c_str());
        return celltype;
    }
    celltype = new CellType(name, libcell);
    name_celltypes.emplace(name, celltype);
    celltypes.push_back(celltype);
    return celltype;
}

Cell* Database::addCell(const string& name, CellType* type) {
    Cell* cell = getCell(name);
    if (cell) {
        logger.warning("cell re-defined: %s", name.c_str());
        if (!cell->ctype()) {
            cell->ctype(type);
        }
        return cell;
    }
    cell = new Cell(name, type);
    name_cells.emplace(name, cell);
    cells.push_back(cell);
    return cell;
}

IOPin* Database::addIOPin(const string& name, const string& netName, const char direction) {
    IOPin* iopin = getIOPin(name);
    if (iopin) {
        logger.warning("IO pin re-defined: %s", name.c_str());
        return iopin;
    }
    iopin = new IOPin(name, netName, direction);
    name_iopins[name] = iopin;
    iopins.push_back(iopin);
    return iopin;
}

Net* Database::addNet(const string& name, const NDR* ndr) {
    Net* net = getNet(name);
    if (net) {
        logger.warning("Net re-defined: %s", name.c_str());
        return net;
    }
    net = new Net(name, ndr);
    name_nets[name] = net;
    nets.push_back(net);
    return net;
}

Row* Database::addRow(const string& name,
                      const string& macro,
                      const int x,
                      const int y,
                      const unsigned xNum,
                      const unsigned yNum,
                      const int orient,
                      const bool flip,
                      const unsigned xStep,
                      const unsigned yStep) {
    Row* newrow = new Row(name, macro, x, y, xNum, yNum, orient, flip, xStep, yStep);
    rows.push_back(newrow);
    return newrow;
}

Track* Database::addTrack(char direction, double start, double num, double step) {
    Track* newtrack = new Track(direction, start, num, step);
    tracks.push_back(newtrack);
    return newtrack;
}

Region* Database::addRegion(const string& name, const char type) {
    Region* region = getRegion(name);
    if (region) {
        logger.warning("Region re-defined: %s", name.c_str());
        return region;
    }
    region = new Region(name, type);
    regions.push_back(region);
    return region;
}

NDR* Database::addNDR(const string& name, const bool hardSpacing) {
    NDR* ndr = getNDR(name);
    if (ndr) {
        logger.warning("NDR re-defined: %s", name.c_str());
        return ndr;
    }
    ndr = new NDR(name, hardSpacing);
    ndrs.emplace(name, ndr);
    return ndr;
}

SNet* Database::addSNet(const string& name) {
    SNet* newsnet = new SNet(name);
    snets.push_back(newsnet);
    return newsnet;
}

long long Database::getCellArea(Region* region) const {
    long long cellArea = 0;
    for (const Cell* cell : cells) {
        if (region && cell->region != region) {
            continue;
        }
        int w = cell->width() / siteW;
        int h = cell->height() / siteH;
        cellArea += w * h;
    }
    return cellArea;
}

long long Database::getFreeArea(Region* region) const {
    unsigned nRegions = getNumRegions();
    long long freeArea = 0;
    for (unsigned i = 0; i != nRegions; ++i) {
        if (region && region != regions[i]) {
            continue;
        }
        freeArea += siteMap->nRegionSites[i];
    }
    return freeArea;
}

long long Database::getHPWL() {
    long long hpwl = 0;
    int nNets = getNumNets();
    for (int i = 0; i < nNets; i++) {
        int nPins = nets[i]->pins.size();
        if (nPins < 2) {
            continue;
        }
        int lx = INT_MAX;
        int ly = INT_MAX;
        int hx = INT_MIN;
        int hy = INT_MIN;
        for (int j = 0; j < nPins; j++) {
            Pin* pin = nets[i]->pins[j];
            int x, y;
            pin->getPinCenter(x, y);
            lx = std::min(lx, x);
            ly = std::min(ly, y);
            hx = std::max(hx, x);
            hy = std::max(hy, y);
        }
        hpwl += (hx - lx) + (hy - ly);
    }
    return hpwl;
}

/* get layer by name */
Layer* Database::getLayer(const string& name) {
    for (Layer& layer : layers) {
        if (layer.name() == name) {
            return &layer;
        }
    }
    return nullptr;
}

/* get routing layer by index : 0=M1 */
Layer* Database::getRLayer(const int index) {
    for (Layer& layer : layers) {
        if (layer.rIndex == index) {
            return &layer;
        }
    }
    return nullptr;
}

/* get cut layer by index : 0=M1/2 */
const Layer* Database::getCLayer(const unsigned index) const {
    for (const Layer& layer : layers) {
        if (layer.cIndex == static_cast<int>(index)) {
            return &layer;
        }
    }
    return nullptr;
}

/* get cell type by name */
CellType* Database::getCellType(const string& name) {
    robin_hood::unordered_map<string, CellType*>::iterator mi = name_celltypes.find(name);
    if (mi == name_celltypes.end()) {
        return nullptr;
    }
    return mi->second;
}

Cell* Database::getCell(const string& name) {
    robin_hood::unordered_map<string, Cell*>::iterator mi = name_cells.find(name);
    if (mi == name_cells.end()) {
        return nullptr;
    }
    return mi->second;
}

Net* Database::getNet(const string& name) {
    robin_hood::unordered_map<string, Net*>::iterator mi = name_nets.find(name);
    if (mi == name_nets.end()) {
        return nullptr;
    }
    return mi->second;
}

Region* Database::getRegion(const string& name) {
    for (Region* region : regions) {
        if (region->name() == name) {
            return region;
        }
    }
    return nullptr;
}

Region* Database::getRegion(const unsigned char id) {
    if (id == Region::InvalidRegion) {
        return nullptr;
    }
    return regions[id];
}

NDR* Database::getNDR(const string& name) const {
    std::map<string, NDR*>::const_iterator mi = ndrs.find(name);
    if (mi == ndrs.end()) {
        return nullptr;
    }
    return mi->second;
}

IOPin* Database::getIOPin(const string& name) const {
    robin_hood::unordered_map<string, IOPin*>::const_iterator mi = name_iopins.find(name);
    if (mi == name_iopins.end()) {
        return nullptr;
    }
    return mi->second;
}

ViaType* Database::getViaType(const string& name) const {
    robin_hood::unordered_map<string, ViaType*>::const_iterator mi = name_viatypes.find(name);
    if (mi == name_viatypes.end()) {
        return nullptr;
    }
    return mi->second;
}

int Database::getCellTypeSpace(const CellType* L, const CellType* R) const {
    return edgetypes->getEdgeSpace(L->edgetypeR, R->edgetypeL);
}

int Database::getCellTypeSpace(const Cell* L, const Cell* R) const { return getCellTypeSpace(L->ctype(), R->ctype()); }

int Database::getContainedSites(
    const int lx, const int ly, const int hx, const int hy, int& slx, int& sly, int& shx, int& shy) const {
    slx = binContainedL(lx, coreLX, coreHX, siteW);
    sly = binContainedL(ly, coreLY, coreHY, siteH);
    shx = binContainedR(hx, coreLX, coreHX, siteW);
    shy = binContainedR(hy, coreLY, coreHY, siteH);
    if (slx > shx || sly > shy) {
        return 0;
    }
    return (shx - slx + 1) * (shy - sly + 1);
}

int Database::getOverlappedSites(
    const int lx, const int ly, const int hx, const int hy, int& slx, int& sly, int& shx, int& shy) const {
    slx = binOverlappedL(lx, coreLX, coreHX, siteW);
    sly = binOverlappedL(ly, coreLY, coreHY, siteH);
    shx = binOverlappedR(hx, coreLX, coreHX, siteW);
    shy = binOverlappedR(hy, coreLY, coreHY, siteH);
    if (slx > shx || sly > shy) {
        return 0;
    }
    return (shx - slx + 1) * (shy - sly + 1);
}

unsigned Database::getNumRLayers() const {
    unsigned numRLayers = 0;
    for (const Layer& layer : layers) {
        if (layer.rIndex != -1) {
            numRLayers++;
        }
    }
    return numRLayers;
}

unsigned Database::getNumCLayers() const {
    unsigned numCLayers = 0;
    for (const Layer& layer : layers) {
        if (layer.cIndex != -1) {
            numCLayers++;
        }
    }
    return numCLayers;
}

unsigned Database::getNumLayers() const { return layers.size(); }

void Database::errorCheck(bool autoFix) {
    vector<Row*>::iterator ri = rows.begin();
    vector<Row*>::iterator re = rows.end();
    bool e_row_exceed_die = false;
    bool w_non_uniform_site_width = false;
    bool w_non_horizontal_row = false;
    int sitewidth = -1;
    for (; ri != re; ++ri) {
        Row* row = *ri;
        if (sitewidth < 0) {
            sitewidth = row->xStep();
        } else if ((unsigned)sitewidth != row->xStep()) {
            w_non_uniform_site_width = true;
        }
        if (row->yNum() != 1) {
            w_non_horizontal_row = true;
        }
        if (row->x() < dieLX) {
            if (autoFix) {
                int exceedSites = ceil((dieLX - row->x()) / (double)row->xStep());
                row->shrinkXNum(exceedSites);
                row->shiftX(exceedSites * row->xStep());
            }
            e_row_exceed_die = true;
        }
        if (row->x() + (int)row->width() > dieHX) {
            if (autoFix) {
                row->xNum((dieHX - row->x()) / row->xStep());
            }
            e_row_exceed_die = true;
        }
    }
    if (e_row_exceed_die) {
        dbIssues.push_back(E_ROW_EXCEED_DIE);
    }
    if (w_non_uniform_site_width) {
        dbIssues.push_back(W_NON_UNIFORM_SITE_WIDTH);
    }
    if (w_non_horizontal_row) {
        dbIssues.push_back(W_NON_HORIZONTAL_ROW);
    }

    bool e_no_net_driving_pin = false;
    bool e_multiple_net_driving_pin = false;
    for (int i = 0; i < (int)nets.size(); i++) {
        for (int j = 0; j < (int)nets[i]->pins.size(); j++) {
            if (nets[i]->pins[j]->type->direction() != 'o') {
                e_no_net_driving_pin = true;
                break;
            }
        }
        for (int j = 0; j < (int)nets[i]->pins.size(); j++) {
            if (nets[i]->pins[j]->type->direction() != 'i') {
                e_multiple_net_driving_pin = true;
                break;
            }
        }
    }
    if (e_no_net_driving_pin) {
        dbIssues.push_back(E_NO_NET_DRIVING_PIN);
    }
    if (e_multiple_net_driving_pin) {
        dbIssues.push_back(E_MULTIPLE_NET_DRIVING_PIN);
    }

    for (int i = 0; i < (int)dbIssues.size(); i++) {
        switch (dbIssues[i]) {
            case E_ROW_EXCEED_DIE:
                logger.warning("row is placed out of die area");
                break;
            case W_NON_UNIFORM_SITE_WIDTH:
                logger.warning("non uniform site width detected");
                break;
            case W_NON_HORIZONTAL_ROW:
                logger.warning("non horizontal row detected");
                break;
            case E_NO_NET_DRIVING_PIN:
                logger.warning("missing net driving pin");
                break;
            case E_MULTIPLE_NET_DRIVING_PIN:
                logger.warning("multiple net driving pin");
                break;
            default:
                break;
        }
    }
}

void Database::checkPlaceError() {
    logger.info("starting checking...");
    int nError = 0;
    vector<Cell*> cells = this->cells;
    sort(cells.begin(), cells.end(), [](const Cell* a, const Cell* b) { return a->lx() < b->lx(); });
    int nCells = cells.size();
    for (int i = 0; i < nCells; i++) {
        Cell* cell_i = cells[i];
        // int lx = cell_i->x;
        int hx = cell_i->hx();
        int ly = cell_i->ly();
        int hy = cell_i->hy();
        for (int j = i + 1; j < nCells; j++) {
            Cell* cell_j = cells[j];
            if (cell_j->lx() >= hx) {
                break;
            }
            if (cell_j->ly() >= hy || cell_j->hy() <= ly) {
                continue;
            }
            nError++;
        }
    }

    logger.info("#overlap=%d", nError);
}

void Database::checkDRCError() {
    logger.info("starting checking...");
    vector<int> nOverlapErrors(3);
    vector<int> nSpacingErrors(3);

    class Metal {
    public:
        Rectangle rect;
        const Cell* cell;
        const IOPin* iopin;
        const SNet* snet;
    };

    vector<int> minSpace(3);
    vector<vector<Metal>> metals(3);

    for (unsigned i = 0; i != 3; ++i) {
        minSpace[i] = getRLayer(i)->spacing;
    }

    for (const Cell* cell : cells) {
        unsigned nPins = cell->numPins();
        for (unsigned j = 0; j != nPins; ++j) {
            Pin* pin = cell->pin(j);
            for (const Geometry& geo : pin->type->shapes) {
                Metal metal;
                metal.rect.lx = cell->lx() + geo.lx;
                metal.rect.hx = cell->lx() + geo.hx;
                metal.rect.ly = cell->ly() + geo.ly;
                metal.rect.hy = cell->ly() + geo.hy;
                metal.cell = cell;
                metal.iopin = nullptr;
                metal.snet = nullptr;
                const int rIndex = geo.layer.rIndex;
                if (rIndex >= 0 && rIndex <= 2) {
                    metals[rIndex].push_back(metal);
                }
            }
        }
    }

    for (const IOPin* iopin : iopins) {
        for (const Geometry& geo : iopin->type->shapes) {
            Metal metal;
            metal.rect.lx = iopin->x + geo.lx;
            metal.rect.hx = iopin->x + geo.hx;
            metal.rect.ly = iopin->y + geo.ly;
            metal.rect.hy = iopin->y + geo.hy;
            metal.cell = nullptr;
            metal.iopin = iopin;
            metal.snet = nullptr;
            const int rIndex = geo.layer.rIndex;
            if (rIndex >= 0 && rIndex <= 2) {
                metals[rIndex].push_back(metal);
            }
        }
    }

    for (const SNet* snet : snets) {
        for (const Geometry& geo : snet->shapes) {
            Metal metal;
            metal.rect.lx = geo.lx;
            metal.rect.hx = geo.hx;
            metal.rect.ly = geo.ly;
            metal.rect.hy = geo.hy;
            metal.cell = nullptr;
            metal.iopin = nullptr;
            metal.snet = snet;
            const int rIndex = geo.layer.rIndex;
            if (rIndex >= 0 && rIndex <= 2) {
                metals[rIndex].push_back(metal);
            }
        }
    }

    for (unsigned i = 0; i != 3; ++i) {
        logger.info("m%d = %u", i + 1, metals[i].size());
        sort(metals[i].begin(), metals[i].end(), [](const Metal& a, const Metal& b) {
            return (a.rect.lx == b.rect.lx) ? (a.rect.ly < b.rect.ly) : (a.rect.lx < b.rect.lx);
        });
    }

    for (unsigned L = 0; L != 3; ++L) {
        unsigned nMetals = metals[L].size();
        int minS = minSpace[L];
        for (unsigned i = 0; i != nMetals; ++i) {
            Metal& mi = metals[L][i];
            // int lx = mi.rect.lx;
            int hx = mi.rect.hx;
            int ly = mi.rect.ly;
            int hy = mi.rect.hy;
            for (unsigned j = i + 1; j != nMetals; ++j) {
                const Metal& mj = metals[L][j];
                if (mj.rect.lx - minS >= hx) {
                    break;
                }
                if (mj.rect.ly - minS >= hy || mj.rect.hy + minS <= ly) {
                    continue;
                }
                if ((mi.cell != NULL && mi.cell == mj.cell) || (mi.iopin != NULL && mi.iopin == mj.iopin) ||
                    (mi.snet != NULL && mi.snet == mj.snet)) {
                    continue;
                }
                ++(nSpacingErrors[L]);
                if (mj.rect.lx >= hx) {
                    continue;
                }
                if (mj.rect.ly >= hy || mj.rect.hy <= ly) {
                    continue;
                }
                ++(nOverlapErrors[L]);
            }
        }
    }

    /*
    vector<Cell*> cells = this->cells;
    sort(cells.begin(), cells.end(), Cell::CompareXInc);
    int nCells = cells.size();
    for(int i=0; i<nCells; i++){
        Cell *cell_i = cells[i];
        //int lx = cell_i->x;
        int hx = cell_i->x + cell_i->width();
        int ly = cell_i->y;
        int hy = cell_i->y + cell_i->height();
        for(int j=i+1; j<nCells; j++){
            Cell *cell_j = cells[j];
            if(cell_j->x >= hx){
                break;
            }
            if(cell_j->y >= hy || cell_j->y + cell_j->height() <= ly){
                continue;
            }
            nError++;
        }
    }
    */

    for (unsigned i = 0; i != 3; ++i) {
        logger.info("#M%u overlaps = %d", i + 1, nOverlapErrors[i]);
        logger.info("#M%u spacings = %d", i + 1, nSpacingErrors[i]);
    }
}

/***** Gate Sizing API *****/
void Database::_update_cell_type_changes(const string& cellName, const string& oldCellTypeName, const string& newCellTypeName) {
    if (cell_type_changes.count(cellName) == 0) {
        // cell_type_changes[cellName] = {oldCellTypeName, newCellTypeName};
        cell_type_changes[cellName] = make_tuple(oldCellTypeName, newCellTypeName, eco_command_count++);
    }else {
        // cell_type_changes[cellName].second = newCellTypeName;
        std::get<1>(cell_type_changes[cellName]) = newCellTypeName;
    }
}

void Database::revertCellTypeChanges(bool reset_changes) {
    for (const auto& [cellName, cellTypeChange] : cell_type_changes) {
        changeCellType(cellName, std::get<0>(cellTypeChange), false);
        if (reset_changes) {
            cell_type_changes.erase(cellName);
        }
    }
}

void Database::resetCellTypeChange(const string& cellName) {
    if (cell_type_changes.count(cellName) == 0) {
        logger.error("Cell type changes not found for cell: %s", cellName.c_str());
        return;
    }
    changeCellType(cellName, std::get<0>(cell_type_changes[cellName]), false);
    cell_type_changes.erase(cellName);
}

void Database::writeEcoCommands(const string& filename)
{
    // put the command strings together
    vector<std::pair<int, string>> eco_commands;
    for (const auto& [cellName, cellTypeChange] : cell_type_changes) {
        eco_commands.emplace_back(std::get<2>(cellTypeChange), "size_cell " + cellName + " " + std::get<1>(cellTypeChange));
    }

    for (const auto& [pin_names, buf_type, buf_name, new_buf_net_name, eco_id] : buffer_insertions) {
        string pin_names_str = "{";
        for (auto& str : pin_names)
        {
            pin_names_str += str;
            if(str != pin_names.back()) {
                pin_names_str += " ";
            }
            else {
                pin_names_str += "}";
            }
        }

        // insert_buffer <{one or more load pin names}> <library buffer name> <new buffer cell name> <new buffered net name>
        eco_commands.emplace_back(eco_id, "insert_buffer " + pin_names_str + " " + buf_type + " " + buf_name + " " + new_buf_net_name);
    }

    // sort eco_commands by eco_id
    std::sort(eco_commands.begin(), eco_commands.end(), [](const auto& a, const auto& b) {
        return a.first < b.first;
    });

    // Write eco_commands to file
    std::ofstream file(filename);
    for (const auto& [eco_id, command] : eco_commands) {
        file << command << '\n';
    }
    file.close();
}

// void Database::writeCellTypeChanges(const string& filename) {
//     std::ofstream file(filename);
//     for (const auto& [cellName, cellTypeChange] : cell_type_changes) {
//         // file << "size_cell " << cellName << " " << cellTypeChange.second << '\n';
//         file << "size_cell " << cellName << " " << std::get<1>(cellTypeChange) << '\n';
//     }
//     file.close();
// }

bool Database::changeCellType(const string& cellName, const string& newCellTypeName, bool updateMapping) {
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return false;
    }
    
    CellType* newCellType = getCellType(newCellTypeName);
    if (!newCellType) {
        logger.error("Cell type not found: %s", newCellTypeName.c_str());
        return false;
    }
    
    // Use the cell's changeCellType method which handles pin compatibility and cleanup
    string oldCellTypeName = cell->ctype()->name;
    cell->changeCellType(newCellType);
    if (updateMapping) {
        _update_cell_type_changes(cellName, oldCellTypeName, newCellTypeName);
    }
    
    return true;
}

bool Database::changeCellTypeByPower(const string& cellName, float targetPower) {
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return false;
    }
    
    if (!liberty_read) {
        logger.error("Liberty file not loaded, cannot perform power-based sizing");
        return false;
    }
    
    string bestCellType = getBestCellSizeByPower(cellName, targetPower);
    if (bestCellType.empty()) {
        return false;
    }
    
    return changeCellType(cellName, bestCellType);
}

vector<string> Database::getAvailableCellSizes(const string& cellName) {
    vector<string> sizes;
    
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return sizes;
    }
    
    if (!liberty_read) {
        logger.error("Liberty file not loaded");
        return sizes;
    }
    
    auto cell_base_type = get_cell_base_type(cell->ctype()->name);
    string cell_base_name = std::get<0>(cell_base_type) + std::get<1>(cell_base_type);
    
    return cell_libs_[gt::MIN]->lib_cells_base_type2sizes_[cell_base_name];
}

float Database::getCellPower(const string& cellTypeName) {
    if (!liberty_read) {
        logger.error("Liberty file not loaded");
        return -1.0f;
    }
    
    auto it = cell_libs_[gt::MIN]->lib_cells_.find(cellTypeName);
    if (it == cell_libs_[gt::MIN]->lib_cells_.end()) {
        logger.error("Cell type not found in liberty library: %s", cellTypeName.c_str());
        return -1.0f;
    }
    
    auto& power_list = it->second->leakage_powers_;
    float max_power = 0.0f;
    for (auto& power : power_list) {
        max_power = std::max(max_power, power);
    }
    
    return max_power;
}

string Database::getCellTypeName(const string& cellName) {
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return "";
    }
    
    if (!cell->ctype()) {
        logger.error("Cell %s has no cell type", cellName.c_str());
        return "";
    }
    
    return cell->ctype()->name;
}

string Database::getCellClassName(const string& cellName) {
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return "";
    }

    if (!cell->ctype()) {
        logger.error("Cell %s has no cell type", cellName.c_str());
        return "";
    }

    return cell->ctype()->cls;
}

string Database::getBestCellSizeByPower(const string& cellName, float targetPower) {
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return "";
    }
    
    if (!liberty_read) {
        logger.error("Liberty file not loaded");
        return "";
    }
    
    auto cell_base_type = get_cell_base_type(cell->ctype()->name);
    string cell_base_name = std::get<0>(cell_base_type) + std::get<1>(cell_base_type);
    
    auto& cell_sizes = cell_libs_[gt::MIN]->lib_cells_base_type2sizes_[cell_base_name];
    
    string best_cell_type = "";
    float best_power_diff = std::numeric_limits<float>::max();
    
    for (const auto& size : cell_sizes) {
        float cell_power = getCellPower(size);
        
        if (cell_power >= 0.0f) {
            float power_diff = std::abs(cell_power - targetPower);
            if (power_diff < best_power_diff) {
                best_power_diff = power_diff;
                best_cell_type = size;
            }
        }
    }
    
    if (best_cell_type.empty()) {
        logger.error("No suitable cell size found for target power %.4f", targetPower);
        return "";
    }
    
    logger.info("Best cell size for target power %.4f: %s (actual power: %.4f)", 
                targetPower, best_cell_type.c_str(), getCellPower(best_cell_type));
    
    return best_cell_type;
}

string Database::increaseCellSize(const string& cellName) {
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return "";
    }
    
    if (!liberty_read) {
        logger.error("Liberty file not loaded");
        return "";
    }
    
    // Get current cell power
    string currentCellType = cell->ctype()->name;
    
    
    // Get available sizes
    vector<string> availableSizes = getAvailableCellSizes(cellName);
    if (availableSizes.empty()) {
        logger.error("No available sizes for cell: %s", cellName.c_str());
        return "";
    }
    
    string nextSizeUp = "";
    // Find the next higher power cell (the next cell in the sorted list)
    for (int i = 0; i < availableSizes.size(); i++) {
        if (availableSizes[i] == currentCellType) {
            if (i < availableSizes.size() - 1) {
                nextSizeUp = availableSizes[i + 1];
                break;
            }
        }
    }
   
    
    if (nextSizeUp.empty()) {
        logger.info("Cell %s is already at maximum size: %s", cellName.c_str(), currentCellType.c_str());
        return currentCellType;
    }
    
    // Change to the next larger size
    bool status = changeCellType(cellName, nextSizeUp);
    if (status) {
        logger.verbose("Increased cell %s size from %s (%.4e) to %s (%.4e)", 
                    cellName.c_str(), currentCellType.c_str(), getCellPower(currentCellType),
                    nextSizeUp.c_str(), getCellPower(nextSizeUp));
    }
    if (!status)
        return "";
    return nextSizeUp;
}

string Database::decreaseCellSize(const string& cellName) {
    Cell* cell = getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return "";
    }
    
    if (!liberty_read) {
        logger.error("Liberty file not loaded");
        return "";
    }
    
    // Get current cell power
    string currentCellType = cell->ctype()->name;
    
    
    // Get available sizes
    vector<string> availableSizes = getAvailableCellSizes(cellName);
    if (availableSizes.empty()) {
        logger.error("No available sizes for cell: %s", cellName.c_str());
        return "";
    }
    
    // Find the next lower power cell (largest power that is smaller than current)
    string nextSizeDown = "";
    for (int i = 0; i < availableSizes.size(); i++) {
        if (availableSizes[i] == currentCellType) {
            if (i > 0) {
                nextSizeDown = availableSizes[i - 1];
                break;
            }
        }
    }
    
    if (nextSizeDown.empty()) {
        logger.info("Cell %s is already at minimum size", cellName.c_str());
        return "";
    }
    
    // Change to the next smaller size
    bool status = changeCellType(cellName, nextSizeDown);
    if (status) {
        logger.info("Decreased cell %s size from %s (%.4e) to %s (%.4e)", 
                    cellName.c_str(), currentCellType.c_str(), getCellPower(currentCellType),
                    nextSizeDown.c_str(), getCellPower(nextSizeDown));
    }

    if (!status) {
        return "";
    }
    return nextSizeDown;
}

// buffering APIS
bool Database::insertBuffer(
    const string& bufferName,    // Name for new buffer instance
    const string& bufferType,    // Cell type name for buffer (e.g., "BUF_X1")
    const string& net_name,                 // Source net to buffer
    vector<string> sink_pin_names,       // Sink pins to move to new net
    int bufferX,                 // X coordinate for buffer placement
    int bufferY                  // Y coordinate for buffer placement
) {

    // 1. Get buffer cell type
    CellType* bufferCellType = getCellType(bufferType);
    if (!bufferCellType) {
        logger.error("Buffer cell type %s not found", bufferType.c_str());
        return false;
    }

    // 2. Create buffer cell instance
    Cell* bufferCell = addCell(bufferName, bufferCellType);
    if (!bufferCell) {
        logger.error("Failed to create buffer cell %s", bufferName.c_str());
        return false;
    }

    // 3. Place the buffer
    bufferCell->place(bufferX, bufferY);
    bufferCell->region = regions[0];

    // 4. Create new net for buffer output
    string outNetName = bufferName + "_out";
    Net* outNet = addNet(outNetName);
    Net* srcNet = getNet(net_name);

    if (!outNet) {
        logger.error("Failed to create output net %s", outNetName.c_str());
        return false;
    }

    // 5. Find buffer input and output pins
    Pin* bufferInPin = nullptr;
    Pin* bufferOutPin = nullptr;
    for (unsigned i = 0; i < bufferCell->numPins(); ++i) {
        Pin* pin = bufferCell->pin(i);
        if (pin->type->direction() == 'i' && pin->type->type() == 's') {  // Input pin
            bufferInPin = pin;
        } else if (pin->type->direction() == 'o') {  // Output pin
            bufferOutPin = pin;
        }
    }

    if (!bufferInPin || !bufferOutPin) {
        logger.error("Buffer %s missing input or output pin", bufferName.c_str());
        return false;
    }

    // 6. Connect buffer input to source net
    bufferInPin->net = srcNet;
    bufferInPin->is_connected = true;
    srcNet->pins.push_back(bufferInPin);

    // 7. Connect buffer output to new net
    bufferOutPin->net = outNet;
    bufferOutPin->is_connected = true;
    outNet->pins.push_back(bufferOutPin);

    // 8. Move sink pins from source net to output net
    for (string sink_name : sink_pin_names) {
        Pin* sink = nullptr;
        for (Pin* pin : srcNet->pins) {
            if (pin->name == sink_name) {
                sink = pin;
                break;
            }
        }
        if (!sink) {
            logger.error("Sink pin %s not found in net %s", sink_name.c_str(), net_name.c_str());
            continue;
        }

        // Remove from source net
        auto it = std::find(srcNet->pins.begin(), srcNet->pins.end(), sink);
        if (it != srcNet->pins.end()) {
            srcNet->pins.erase(it);
        }

        // Add to output net
        sink->net = outNet;
        outNet->pins.push_back(sink);
    }

    // 9: Record buffer insertion
    std::tuple<vector<string>, string, string, string, int> tup = {sink_pin_names, bufferType, bufferName, outNet->name, eco_command_count++};
    buffer_insertions.push_back(tup);

    return true;
}

bool Database::test_buffering()
{
    string buffer_type = "BUFx12_ASAP7_75t_R";
    // randomly pick a net
    Net* net = nets[rand() % nets.size()];
    logger.info("Selected net for buffering: %s", net->name.c_str());

    // randomly pick a pin from net
    // make sure the pin is an input pin
    Pin* sink_pin;
    for (auto& pin : net->pins)
    {
        if (pin->type->direction() == 'i') {
            sink_pin = pin;
        }
    }
    if (!sink_pin)
        logger.error("No suitable sink pin found for buffering");
    else
        logger.info("Selected sink pin for buffering: %s", sink_pin->name.c_str());

    // find the src pin of net
    Pin* src_pin = nullptr;
    for (Pin* pin : net->pins) {
        if (pin->type->direction() == 'i') {
            src_pin = pin;
            break;
        }
    }

    // find the pos of the src pin
    int src_x, src_y;
    src_pin->getPinCenter(src_x, src_y);

    // find the pos of the sink pin
    int sink_x, sink_y;
    sink_pin->getPinCenter(sink_x, sink_y);

    int x = (src_x + sink_x) / 2;
    int y = (src_y + sink_y) / 2;

    string buffer_name = "test_buf";

    logger.info("Number of nets before buffering: %zu", nets.size());

    // Call the insertBuffer function with the selected parameters
    bool success = insertBuffer(buffer_name, buffer_type, net->name, { sink_pin->name }, x, y);

    // print out the number of nets after buffering
    logger.info("Number of nets after buffering: %zu", nets.size());

    return success;
}