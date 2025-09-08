#include "Cell.h"

#include "DatabaseClass.h"
#include "Geometry.h"
#include "Pin.h"
#include "common/lib/Liberty.h"

using namespace db;

/***** Cell *****/

Cell::~Cell() {
    for (Pin* pin : _pins) {
        delete pin;
    }
    _pins.clear();
}

Pin* Cell::pin(const string& name) const {
    for (Pin* pin : _pins) {
        if (pin->type->name() == name) {
            return pin;
        }
    }
    return nullptr;
}

void Cell::ctype(CellType* t) {
    if (!t) {
        return;
    }
    if (_type) {
        logger.error("type of cell %s already set", _name.c_str());
        return;
    }
    _type = t;
    ++(_type->usedCount);
    _pins.resize(_type->pins.size(), nullptr);
    for (unsigned i = 0; i != _pins.size(); ++i) {
        _pins[i] = new Pin(this, i);
    }
}

 void Cell::changeCellType(CellType* newType) {
     if (!newType) {
         logger.error("Cannot change to null cell type");
         return;
     }
     
     CellType* oldType = _type;
     std::string oldTypeName = oldType ? oldType->name : "unknown";
     
     if (_type) {
         // Check pin compatibility
         if (_type->pins.size() != newType->pins.size()) {
             logger.error("Pin count mismatch: old type has %zu pins, new type has %zu pins", 
                         _type->pins.size(), newType->pins.size());
             return;
         }
         
         // Validate pin names and directions match
         for (size_t i = 0; i < _type->pins.size(); ++i) {
             if (_type->pins[i]->name() != newType->pins[i]->name()) {
                 logger.error("Pin name mismatch at position %zu: '%s' vs '%s'", 
                             i, _type->pins[i]->name().c_str(), newType->pins[i]->name().c_str());
                 return;
             }
             if (_type->pins[i]->direction() != newType->pins[i]->direction()) {
                 logger.error("Pin direction mismatch for pin '%s'", _type->pins[i]->name().c_str());
                 return;
             }
         }
         
         // Update reference counts
         --(_type->usedCount);
         
         // Clean up existing pins
        //  for (Pin* pin : _pins) {
        //      delete pin;
        //  }
        //  _pins.clear();
     }
     
     // Set new type
     _type = newType;
     ++(_type->usedCount);
     
     // Create new pins with updated capacitance information
    //  _pins.resize(_type->pins.size(), nullptr);
    //  for (unsigned i = 0; i != _pins.size(); ++i) {
    //      _pins[i] = new Pin(this, i);
    //  }
     
     logger.info("Successfully changed cell '%s' type from '%s' to '%s'", 
                _name.c_str(), oldTypeName.c_str(), newType->name.c_str());
 }

int Cell::lx() const { return _lx; }
int Cell::ly() const { return _ly; }
int Cell::orient() const { return _orient; }

bool Cell::placed() const { return (lx() != INT_MIN) && (ly() != INT_MIN); }
// int Cell::siteWidth() const { return width() / database.siteW; }
// int Cell::siteHeight() const { return height() / database.siteH; }

void Cell::place(int x, int y) {
    if (_fixed) {
        logger.warning("moving fixed cell %s to (%d,%d)", _name.c_str(), x, y);
    }
    _lx = x;
    _ly = y;
}

void Cell::place(int x, int y, int orient) {
    if (_fixed) {
        logger.warning("moving fixed cell %s to (%d,%d)", _name.c_str(), x, y);
    }
    _lx = x;
    _ly = y;
    _orient = orient;
}

void Cell::unplace() {
    if (_fixed) {
        logger.warning("unplace fixed cell %s", _name.c_str());
    }
    _lx = _ly = INT_MIN;
    _orient = -1;
}

/***** Cell Type *****/

CellType::~CellType() {
    for (PinType* pin : pins) {
        delete pin;
    }
}

PinType* CellType::addPin(const string& name, const char direction, const char type) {
    PinType* newpintype = new PinType(name, direction, type);
    pins.push_back(newpintype);
    return newpintype;
}

PinType* CellType::getPin(string& name) {
    for (int i = 0; i < (int)pins.size(); i++) {
        if (pins[i]->name() == name) {
            return pins[i];
        }
    }
    return nullptr;
}

void CellType::setOrigin(int x, int y) {
    _originX = x;
    _originY = y;
}

bool CellType::operator==(const CellType& r) const {
    if (width != r.width || height != r.height) {
        return false;
    } else if (_originX != r.originX() || _originY != r.originY() || _symmetry != r.symmetry() ||
               pins.size() != r.pins.size()) {
        return false;
    } else if (edgetypeL != r.edgetypeL || edgetypeR != r.edgetypeR) {
        return false;
    } else {
        //  return PinType::comparePin(pins, r.pins);
        for (unsigned i = 0; i != pins.size(); ++i) {
            if (*pins[i] != *r.pins[i]) {
                return false;
            }
        }
    }
    return true;
}
